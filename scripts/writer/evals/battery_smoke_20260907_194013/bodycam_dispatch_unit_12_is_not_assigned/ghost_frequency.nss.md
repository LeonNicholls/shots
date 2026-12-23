Title: GHOST FREQUENCY
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: bodycam_dispatch
Global Style: Cinematic

/*== CAST ==
@MILLER
dna: Lean, weather-beaten tactical patrol officer with tired sunken eyes, close-cropped brown hair, taut jawline, rigid procedural posture, alert tactical scanning habits.
presence: on_camera
sex: male
age: 30s
voice: Low gravelly baritone, clipped radio cadence, professional calm strained by rising adrenaline.wav
wardrobe_default: Navy tactical patrol uniform, high-visibility ballistic vest with MOLLE webbing, duty belt with holster, tactical chest-mounted bodycam with illuminated green LED, badge #4412
engine: Obsessive procedural adherence to protect civilian life while battling the rising dread of isolation and deception.
tics: Taps index finger rhythmically against the bodycam record toggle; Rubs chin with gloved thumb when analyzing conflicting data
mask_crack: Sudden heavy breath catching in his throat when the CAD terminal displays 'NO RECORD' while the dispatch voice still echoes in his earpiece.
gait: Deliberate heel-to-toe tactical sweep, keeping center of gravity low and weapon side protected.
business_default: Holding high-lumen tactical flashlight in weak hand, resting strong hand near duty sidearm holster
softening_target: A worn silver St. Michael medal clipped to the inner collar of his vest, touched instinctively before approaching an unlit threshold.
voice_profile: Controlled, gravelly law enforcement cadence with tight tactical breathing

@DISPATCH
presence: voice_only
voice: Crisp, flat institutional cadence filtered through narrowband police radio compression and sidetone hiss.wav
voice_profile: Crisp, unflappable institutional dispatcher delivery over radio static
engine: Maintain rigid protocol, verify officer safety, and enforce procedural reality.
audio_bed:
  actual: Narrowband VHF police channel with standard 800MHz digital vocoder compression, 750Hz DTMF bursts, and squelch tails
  claimed: Municipal dispatch center with low hum of CAD servers and distant keyboard clicks

== PROPS ==
$TACTICAL_FLASHLIGHT: Heavy matte-black anodized aluminum tactical flashlight with a high-intensity 1200-lumen LED beam casting sharp circular throw and harsh shadows.
  placement: held(@MILLER)

$CAD_TERMINAL: Ruggedized tactical wrist/chest mobile data terminal with monochrome green LCD display showing duty status, dispatch queue timestamps, and CAD call logs.
  placement: surface({on_porch_zone}, chest_mount)

$TACTICAL_PEN: Black matte tungsten carbide tactical pen clipped to duty vest pocket.
  placement: held(@MILLER)

$DUTY_NOTEPAD: Pocket-sized spiraled police notepad with handwritten call notes: '23:04 - 10-72 Domestic - 144 Elmwood - Complainant Vance'.
  placement: surface({on_porch_zone}, vest_pocket)

$ROGUE_ANTENNA: Thin flexible black whip antenna protruding 3 inches through the brass mail slot of the front door, connected to a concealed transmitter.
  placement: surface({at_door_outside_zone}, door_slot)

$PADLOCK_AND_CHAIN: Heavy hardened steel padlock looped through a steel eyebolt on the exterior porch frame, showing fresh silver friction gouges and unoxidized brass shavings.
  placement: surface({at_door_outside_zone}, door_frame)
  role: solving_clue
  clue: true

== ZONES ==
{at_door_outside_zone}
posture: standing
furniture: at door outside zone area
facing: north

{on_porch_zone}
posture: standing
furniture: on porch zone area
facing: south

{on_porch_step_zone}
posture: standing
furniture: on porch step zone area
facing: south

{on_walkway_zone}
posture: standing
furniture: on walkway zone area
facing: south

{on_sidewalk_zone}
posture: standing
furniture: on sidewalk zone area
facing: south

{through_window_zone}
posture: standing
furniture: through window zone area
facing: south

{in_driveway_zone}
posture: standing
furniture: in driveway zone area
facing: south

{at_mailbox_zone}
posture: standing
furniture: at mailbox zone area
facing: south

== SETS ==
#SUBURBAN_FRONT_PORCH
slug: EXT. SUBURBAN FRONT PORCH - NIGHT
set_id: front_porch_driveway
desc: American suburban front exterior under heavy overcast midnight skies: weathered wooden front porch with paint peeling on the balustrades, concrete steps leading down to a cracked walkway, dark asphalt driveway flanked by an overgrown lawn, and a heavy wooden front door flanked by narrow frosted sidelight windows. Ambient illumination from a distant flickering sodium streetlamp.
size_m: [13.0, 10.0, 3.5]
zones: {at_door_outside_zone}, {on_porch_zone}, {on_porch_step_zone}, {on_walkway_zone}, {on_sidewalk_zone}, {through_window_zone}, {in_driveway_zone}, {at_mailbox_zone}
walls:
  north: outdoor vinyl siding house facade
  south: outdoor vinyl siding house facade
  east: outdoor vinyl siding house facade
  west: outdoor vinyl siding house facade
lighting:
  key: warm practical
  fill: 4000K
  contrast: 3:1
  palette: atmospheric moody shadows
  film: Kodak Vision3 500T

== CAMERAS ==
%BODYCAM_01
mount: chest(@MILLER), height_m: 1.4
lens: 2.8mm ultra-wide fisheye, FOV 140 deg, dynamic tilt synchronized with torso movement
mode: color_lowlight
degradation: 720p, 24fps, h264_macroblocking in low-light shadows, high-contrast flashlight bloom, digital sensor noise
osd: "AXON BODY 3 | UNIT 4-A | %Y-%m-%d %H:%M:%S"

==*/

#SUBURBAN_FRONT_PORCH

Overcast midnight sky. A distant amber sodium glow reflects off the wet asphalt of the {in_driveway_zone}.

>> the_dispatched_threshold | part: 1 | cam: %BODYCAM_01 | timestamp: 23:04:14 | pov: true
  blocking:
    @MILLER: {on_walkway_zone} -> {on_porch_zone} standing, advancing_threshold

The fisheye lens of %BODYCAM_01 smears with digital sensor noise as @MILLER walks past the {at_mailbox_zone} and {on_sidewalk_zone}, stepping from the {on_walkway_zone} up the {on_porch_step_zone} to the {on_porch_zone}.

The harsh 1200-lumen beam of the $TACTICAL_FLASHLIGHT cuts through the damp fog, locking onto the dark entryway.

INSERT: the $PADLOCK_AND_CHAIN — looped through the exterior door frame, fresh silver gouges and brass shavings gleam under the beam.

MILLER
Unit 4-A on scene at 144 Elmwood for the ten-seventy-two. Exterior porch has a heavy padlock on the frame.

A two-second acoustic cross-talk buzz drones through his earpiece, layered with a low sixty-hertz hum.

DISPATCH (V.O.)
(static burst, dead tone)
...

MILLER
Dispatch, confirm complainant Vance is inside?

Silence. Then a single high-pitched automated query tone CHIRPS over the dead channel.

>> the_silent_channel | part: 2 | cam: %BODYCAM_01 | timestamp: 23:14:30 | pov: true
  blocking:
    @MILLER: {on_porch_zone} -> {through_window_zone} standing, checking_interior

@MILLER pivots toward the {through_window_zone}, the bodycam frame blurring with motion smear as he peers past the frosted sidelight glass into complete blackness.

He pulls the $DUTY_NOTEPAD from his pocket, cross-referencing his scribbled call notes before tapping his chest-mounted $CAD_TERMINAL with his gloved thumb.

INSERT: the $CAD_TERMINAL — the monochrome LCD screen flashes green in the dark: 'UNIT 4-A: ACTIVE PATROL - NO ACTIVE CAD INCIDENT'.

MILLER
Dispatch, Unit 4-A. Residence is pitch black. Zero domestic audio. Re-checking CAD incident log.

DISPATCH (V.O.)
(sharp breath, radio squelch)
Unit 4-A, say again your location? Central CAD shows you unassigned on sector patrol. We have no record of a domestic call at 144 Elmwood. Who authorized your dispatch?

>> the_ghost_frequency | part: 3 | cam: %BODYCAM_01 | timestamp: 23:24:10 | pov: true
  blocking:
    @MILLER: {through_window_zone} -> {at_door_outside_zone} standing, closing_distance

DISPATCH (V.O.)
Unit 4-A, you are four miles outside your sector. Break contact and return to station code one immediately.

The flashlight beam jerks downward with high-gain motion blur as @MILLER steps to {at_door_outside_zone}, training the $TACTICAL_FLASHLIGHT along the bottom edge of the heavy door.

MILLER
Negative, Dispatch. The call came through on tactical sub-band. Central simulcast has forty-two milliseconds of repeater latency and a squelch tail. That transmission had zero lag, and my audio buffer logged a sixty-hertz ground hum matching the electric meter on this wall.

INSERT: the $ROGUE_ANTENNA — a three-inch black whip protruding through the brass mail slot, vibrating in exact sync with the carrier wave.

MILLER
The frequency didn't come from headquarters. It's broadcasting from inside this house.

>> the_point_of_origin | part: 4 | cam: %BODYCAM_01 | timestamp: 23:25:30 | pov: true
  blocking:
    @MILLER: {at_door_outside_zone} standing, breaching_threshold

@MILLER draws his $TACTICAL_PEN and wedges the hardened tip into the mail slot, hooking the $ROGUE_ANTENNA.

INSERT: the $ROGUE_ANTENNA — the tungsten tip levers the wire outward, triggering a piercing blast of RF feedback across the radio.

MILLER
(whispering, sidearm drawn)
It was a spoofed frequency. I'm in the kill zone.

@MILLER kicks the unlatched door frame beside the $PADLOCK_AND_CHAIN.

The bodycam feed flares with blinding flashlight bloom and motion smear as the door swings open. A dark silhouette shifts in the hallway gloom ahead.

Static tears the audio feed. The OSD timestamp freezes at 23:26:00.

FADE OUT.
