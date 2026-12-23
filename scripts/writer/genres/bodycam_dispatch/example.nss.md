Title: SECTOR FOUR BREACH
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: bodycam_dispatch
Global Style: Cinematic

/\*== CAST ==
@OFFICER_REYES
dna: 30-something male patrol officer, tactical high-collar dark uniform, duty rig, heavy combat gloves, flashlight mounted to left hand, rapid disciplined breathing
sex: male
age: 30s
voice: voices/OFFICER_REYES.wav
wardrobe_default: dark tactical duty uniform, tactical vest, badge, duty belt
engine: Executes tactical protocol with rigid adherence to maintain control in unknown environments
tics: Sweeps flashlight beam twice in horizontal arcs before clearing corners
mask_crack: Breath audibly catches in mic and hand tremor shakes flashlight beam when anomalous footprint is found
gait: Measured tactical heel-to-toe patrol pace
business_default: Adjusting shoulder mic, sweeping beam across structural pillars
softening_target: Calm, official dispatch tone ("Unit 214 on scene, checking perimeter")
voice_profile: Gravelly, focused tactical baritone with slight respiratory strain

@DISPATCH_KAY
presence: voice_only
sex: female
age: 40s
voice: voices/DISPATCH_KAY.wav
engine: Triage and routing officer managing multiple active regional emergencies under high pressure
tics: Rapid key clatter before radio bursts
mask_crack: Cadence abruptly halts and mic keying clicks when facility database returns classified flag
voice_profile: Fast, clean public safety frequency voice with squelch bursts
audio_bed:
claimed: Central Dispatch switchboard — radio squelch, keyboard clicks, multiple channel murmur
actual: Emergency channel with intermittent 60Hz repeater hum and heavy packet compression

== CAMERAS ==
%BODYCAM_01
mount: chest_bodycam
lens: 14mm_fisheye
degradation: 720p, high_gain_noise, flashlight_bloom, motion_smear
osd: "AXON BODY 3 | UNIT 214 | %H:%M:%S"

== PROPS ==
$TACTICAL_FLASHLIGHT: heavy matte-black LED tactical torch casting high-intensity 6500K beam cone with sharp falloff
  placement: held(@OFFICER_REYES)
$PADLOCK_CHAIN: heavy hardened steel chain with fresh bolt-cutter slice mark hanging from steel warehouse latch
role: solving_clue
placement: surface({entry_threshold}, door_frame)
$DISPATCH_CLIPBOARD: aluminum tactical clipboard with printout dispatch log and building schematic
  placement: surface({entry_threshold}, door_frame)
$BREACH_SEAL: red tamper-evident vinyl barcode seal split down the center
placement: surface({corridor_aisle}, metal_cabinet)

== ZONES ==
{entry_threshold}
posture: standing
furniture: heavy steel double doors with broken security chain
facing: north
wall: south

{corridor_aisle}
posture: standing
furniture: narrow concrete corridor lined with heavy industrial conduit
facing: north
wall: north

== SETS ==
#INDUSTRIAL_FACILITY
slug: INT. ABANDONED SILO - NIGHT
set_id: convenience_store
desc: cavernous concrete industrial facility with hanging conduit, puddles on cracked floors, and pitch-black ceiling
size_m: [6.0, 8.0, 4.0]
zones: {entry_threshold}, {corridor_aisle}
walls:
south: heavy metal entryway and reinforced security frame
north: deep storage bay vanishing into pitch darkness
east: concrete wall with high-voltage conduit runs
west: corrugated steel partition with access doors
lighting:
key: flashlight_beam 6500K
fill: ambient_black 0.05
contrast: 10:1
palette: tactical black, concrete grey, beam white, warning red
film: Digital Sensor Noise ISO 6400
==\*/

#INDUSTRIAL_FACILITY

Pitch darkness. The harsh white cone of the $TACTICAL_FLASHLIGHT cuts across wet concrete.

> > the_arrival | part: 1 | cam: %BODYCAM_01 | timestamp: 02:44:10 | pov: true
> > blocking:

    @OFFICER_REYES: {entry_threshold} standing, inspecting_lock

@OFFICER_REYES pushes the heavy door forward. The beam sweeps across the $PADLOCK_CHAIN.

A burst of radio squelch breaks the silence.

DISPATCH_KAY (V.O.)
Unit 214, confirm your 10-20. Alarm company reports silent trip at Sector Four sub-level.

OFFICER_REYES
Unit 214 is on scene at the north bay. Exterior chain is cut clean through. Fresh metal shavings on the sill.

INSERT: the $PADLOCK_CHAIN — under the white flashlight glare, the shear marks are bright silver and unoxidized.

> > the_interior_sweep | part: 2 | cam: %BODYCAM_01 | timestamp: 02:45:22 | pov: true
> > blocking:

    @OFFICER_REYES: {entry_threshold} -> {corridor_aisle} standing, advancing_beam

@OFFICER_REYES steps into the {corridor_aisle}, beam tracking along the high-voltage conduit.

OFFICER_REYES
Facility is cold. No sign of security personnel. Moving down corridor Alpha.

DISPATCH_KAY (V.O.)
Copy 214. Keyholder states the building has been decommissioned since 2018. Nobody should have power access.

The flashlight beam strikes the $BREACH_SEAL on a steel cabinet. The red vinyl seal is sliced open, and behind it, a cooling fan WHIRS to life.

OFFICER_REYES
Keyholder is wrong, Dispatch. Industrial circuits in here are drawing active load.

> > the_radio_contradiction | part: 3 | cam: %BODYCAM_01 | timestamp: 02:46:45 | pov: true
> > blocking:

    @OFFICER_REYES: {corridor_aisle} standing, raising_torch

@OFFICER_REYES lifts the $TACTICAL_FLASHLIGHT higher, illuminating fresh bootprints stamped into the dust on the floor.

The radio crackles with urgent static.

DISPATCH_KAY (V.O.)
Unit 214, pull back immediately. State police are advising that Sector Four facility was leased off-book three days ago.

OFFICER_REYES
(whispering, tactical calm)
Dispatch... the fresh cut chain at the gate wasn't cut from the outside.

> > the_breach_climax | part: 4 | cam: %BODYCAM_01 | timestamp: 02:47:30 | pov: true
> > blocking:

    @OFFICER_REYES: {corridor_aisle} standing, holding_ground

@OFFICER_REYES points the beam at the interior side of the doorway.

INSERT: the $PADLOCK_CHAIN — the links and mounting brackets were pried open from inside the room.

OFFICER_REYES
Whoever cut the lock didn't break in. They broke out.

A heavy metallic CLANG rings out in the darkness ahead. The bodycam beam jerks upward into the blackness.

> FADE OUT.
