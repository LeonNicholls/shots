Title: CAMERA FOUR
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: security_cam
Global Style: Cinematic

/\*== CAST ==
@MARCUS
dna: 50-something male night manager, hi-vis vest over gray hoodie, heavy build, unhurried weariness
sex: male
age: 50s
voice: voices/MARCUS.wav
wardrobe_default: orange hi-vis vest, gray hoodie, work boots, key ring on belt
engine: Treats the night shift as penance he has stopped questioning
tics: Jingles the key ring against his thigh, hums two bars of the same tune and stops
mask_crack: The humming cuts off and he stands very still with his head slightly tilted, listening
gait: Heavy, flat-footed, economical — never a wasted step
business_default: Initialing the clipboard, thumbing the flashlight on and off
voice_profile: Low murmured bass, talks to the building more than to himself

@THE_FIGURE
dna: tall motionless human silhouette, dark rain-slick coat, posture too straight, face never resolving past compression
render_fidelity: below_noise_floor
sex: indeterminate
age: indeterminate
engine: Exists to be recorded
gait: Never seen moving — only already elsewhere

== PROPS ==
$MONITOR_BANK: four stacked CRT monitors showing the facility's portrait feeds, labeled 01-04
  placement: surface({office_desk}, steel_top)
$CLIPBOARD: rounds clipboard with checklist, pen on a string
placement: held(@MARCUS)
$FLASHLIGHT: aluminum flashlight with weak yellowing beam
  placement: held(@MARCUS)
$KEY_RING: heavy ring of brass keys on a belt clip
placement: held(@MARCUS)

== ZONES ==
{office_desk}
posture: seated
furniture: steel desk with monitor bank and intake window
facing: north
wall: south

{corridor_a}
posture: standing
furniture: long row of roll-up storage unit doors, fluorescent tubes
facing: north
wall: east

{corridor_b}
posture: standing
furniture: identical unit row, one flickering tube, floor drain
facing: south
wall: west

{dock_door}
posture: standing
furniture: chained roll-up loading door with push-bar exit
facing: south
wall: north
role: entrance

== SETS ==
#STORALL_FACILITY
slug: INT. STOR-ALL SELF STORAGE - NIGHT
set_id: storall_facility
desc: dead-quiet self-storage facility at 3 AM, mint-green roll-up doors, buzzing fluorescents, polished concrete reflecting the OSD glow
size_m: [24, 8, 3.2]
zones: {office_desk}, {corridor_a}, {corridor_b}, {dock_door}
walls:
north: chained loading dock door
south: office wall with intake window
east: unit row A, mint-green roll-ups
west: unit row B, mint-green roll-ups
lighting:
key: fluorescent_tube_cool 4800K
fill: crt_glow 6000K
contrast: 8:1
palette: mint green, concrete gray, osd white
film: none — sensor-native per camera degradation

== CAMERAS ==
%CAM_01_OFFICE
mount: wall(south, {office_desk}), height_m: 2.5
lens: 2.8mm wide, tilt: -25
mode: color_lowlight
degradation: 720p, 12fps, h264_macroblocking, mild_rolling_shutter
osd: "CAM 01 OFFICE | %H:%M:%S"

%CAM_02_CORR_A
mount: wall(south, {corridor_a}), height_m: 2.8
lens: 4mm, tilt: -15
mode: ir_nightvision
degradation: 480p, 8fps, ir_bloom, interlace_combing
osd: "CAM 02 CORR-A | %H:%M:%S"

%CAM_03_CORR_B
mount: wall(north, {corridor_b}), height_m: 2.8
lens: 4mm, tilt: -15
mode: ir_nightvision
degradation: 480p, 8fps, ir_bloom, dropped_frames
osd: "CAM 03 CORR-B | %H:%M:%S"

%CAM_04_DOCK
mount: wall(south, {dock_door}), height_m: 3.0
lens: 2.8mm wide, tilt: -30
mode: bw
degradation: 480p, 10fps, sensor_noise, vertical_smear
osd: "CAM 04 DOCK | %H:%M:%S"
==\*/

#STORALL_FACILITY

> CARD: The following footage was recovered from the STOR-ALL facility DVR, night of March 14. It is presented unedited, in feed order.

> > the_rounds | part: 1 | cam: %CAM_01_OFFICE | timestamp: 03:02:11
> > blocking:

    @MARCUS: {office_desk} seated, initialing

@MARCUS initials the $CLIPBOARD, hums two bars, stops. On the $MONITOR_BANK behind him, four quiet portrait feeds glow.

MARCUS
(murmured)
Three o'clock. You and me, building.

> > corridor_pass | part: 1 | cam: %CAM_02_CORR_A | timestamp: 03:04:36
> > blocking:

    @MARCUS: {corridor_a} standing, walking_deep

@MARCUS recedes down the unit row into the IR bloom, $FLASHLIGHT sweeping, $KEY_RING jingling faintly in the camera mic.

> > the_glitch | part: 1 | cam: %CAM_04_DOCK | timestamp: 03:04:41
> > blocking:

    (empty)

The chained {dock_door}, motionless. For three frames — something tall stands at the far edge of frame. Then does not.

> > the_discrepancy | part: 2 | cam: %CAM_03_CORR_B | timestamp: 03:09:12
> > blocking:

    @THE_FIGURE: {corridor_b} standing, facing_lens

@THE_FIGURE stands mid-corridor, perfectly still, coat drinking the IR light.

Insert: the OSD — CAM 03 CORR-B | 03:09:12.

> > the_clean_door | part: 2 | cam: %CAM_04_DOCK | timestamp: 03:09:12
> > blocking:

    (empty)

Insert: the OSD — CAM 04 DOCK | 03:09:12. The only entrance. Chained. Untouched all night.

> > the_pass | part: 3 | cam: %CAM_03_CORR_B | timestamp: 03:11:47
> > blocking:

    @MARCUS: {corridor_b} standing, walking_deep
    @THE_FIGURE: {corridor_b} standing, behind_marcus

@MARCUS walks the row, checking padlocks. Ten meters behind him, @THE_FIGURE holds absolutely still. @MARCUS turns — the corridor behind him is empty. The humming cuts off. He tilts his head, listening.

> SIGNAL LOST.

> > the_failures | part: 3 | cam: %CAM_02_CORR_A | timestamp: 03:14:03
> > blocking:

    (empty)

Empty corridor. The flickering tube stutters —

> SIGNAL LOST.

> > the_monitor | part: 4 | cam: %CAM_01_OFFICE | timestamp: 03:19:55
> > blocking:

    @MARCUS: {office_desk} seated, leaning_in

@MARCUS frowns at the $MONITOR_BANK — feeds 02 and 03 are snow. Feed 04 still runs.

Insert: monitor 04 — the dock, and @THE_FIGURE standing against the chained door, closer to its lens than anything all night.

MARCUS
(barely audible)
Nobody came in.

> > the_last_camera | part: 4 | cam: %CAM_01_OFFICE | timestamp: 03:26:40
> > blocking:

    @MARCUS: {office_desk} seated, frozen
    @THE_FIGURE: {office_desk} standing, behind_marcus

Insert: monitor 01 — this room, this desk, @MARCUS in his chair, and @THE_FIGURE directly behind him.

@MARCUS spins. The office is empty. He turns back to the monitor.

On the feed, @THE_FIGURE has not moved. On the feed, it is closer.

> SIGNAL LOST.

> CARD: Marcus Reed clocked out at 3:27 AM by keycard. The facility's DVR contains no footage after this point. Mr. Reed has declined all interviews.

> FADE OUT.
