Title: HADAL THREE THOUSAND
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: bathysphere_descent
Global Style: Cinematic

/*== CAST ==
@DR_ARIS
  dna: 50-something male deep-sea pilot, weathered features, silver stubble, faded orange neoprene dive sweater, steady calm grip on ballast controls
  sex: male
  age: 50s
  voice: voices/DR_ARIS.wav
  wardrobe_default: orange heavy wool dive sweater, dark waterproof trousers, brass stopwatch on lanyard
  engine: Governs his life by hydrodynamic physics; refuses to panic as long as pressure differentials remain solvable
  tics: Checks hull seam condensation with bare thumb, taps barometer bezel
  mask_crack: Hand freezes on valve handle when sonar echo returns an impossible acoustic frequency
  gait: Stationary — seated at primary pilot console
  business_default: Adjusting oxygen bleed rate, tapping analog pressure dials
  softening_target: Quiet, gravelly reassurance ("Pressure is just water looking for a friend")
  voice_profile: Deep, resonant, slow maritime baritone

@ELENA
  dna: 30-something female marine acoustic specialist, dark hair pulled back in tight clip, thermal fleece over slate vest, glowing green CRT reflection in her glasses
  sex: female
  age: 30s
  voice: voices/ELENA.wav
  wardrobe_default: gray thermal fleece, fingerless wool gloves, audio monitoring headset
  engine: Driven by scientific discovery; willing to push safety margins to document unknown benthic signals
  tics: Bites lower lip while analyzing waterfall sonar traces, rewinds digital hydrophone reel
  mask_crack: Pitch rises and voice drops to hurried whisper when signal source matches no known biology
  gait: Stationary — seated at acoustic sonar bench
  business_default: Adjusting acoustic gain, logging decibel frequencies on digital slate
  softening_target: Sharp intellectual focus with rapid-fire technical diction
  voice_profile: Clear, analytical alto with precise acoustic terminology

@SURFACE_TENDER
  presence: voice_only
  sex: male
  age: 40s
  voice: voices/SURFACE_TENDER.wav
  engine: Surface vessel winch supervisor balancing cable tension against ocean swell
  tics: Squelch click before reporting winch wire drum counts
  mask_crack: Voice breaks into clipped shouting when winch brake slips
  voice_profile: Crackling VHF marine radio voice with acoustic wave slap
  audio_bed:
    claimed: Research ship bridge — diesel engine drone, radar clicks, rolling swell creak
    actual: Weak VHF link through thermocline layer with increasing carrier hiss

== MOTIFS ==
&BIOLUMINESCENT_BLOOM
  dna: shimmering clusters of electric-cyan and emerald bioluminescent particles drifting past thick quartz porthole

== PROPS ==
$DEPTH_TELEMETRY_GAUGE: heavy brass circular pressure depth gauge with mechanical needle pointing past 3200 METERS
  role: solving_clue
  placement: surface({pilot_station}, bulkhead_panel)
$SONAR_HYDROPHONE_SCREEN: circular amber CRT display showing radial sweep line and rhythmic acoustic pulse rings
  placement: surface({sonar_station}, equipment_rack)
$EMERGENCY_BALLAST_VALVE: red-painted cast iron wheel valve mounted to high-pressure pneumatic manifold
  placement: surface({pilot_station}, bulkhead_panel)

== ZONES ==
{pilot_station}
  posture: seated
  furniture: welded steel pilot chair with ballast control levers and forward quartz viewport
  facing: west
  wall: east

{sonar_station}
  posture: seated
  furniture: compact equipment bench with hydrophone recording rack and acoustic displays
  facing: west
  wall: east

== SETS ==
#BATHYSPHERE_INTERIOR
  slug: INT. RESEARCH BATHYSPHERE - 3200M DEPTH
  set_id: convenience_store
  desc: tight 3-meter spherical pressure hull packed with oxygen scrubbers, illuminated dials, and a thick 200mm circular quartz viewport
  size_m: [3.0, 3.0, 2.4]
  zones: {pilot_station}, {sonar_station}
  walls:
    west:  heavy forward steel bulkhead with main quartz viewport and ballast manifold
    east:  curved pressure hull with hatch clamp and oxygen tanks
    north: sonar instrumentation rack and hydrophone patch bay
    south: battery banks and electrical distribution panel
  lighting:
    key:      porthole_abyss_cyan 6500K
    fill:     sonar_amber_glow 2800K
    contrast: 6:1
    palette:  abyss black, cyan bloom, brass gold, rust orange
    film:     Kodak Vision3 500T
==*/

#BATHYSPHERE_INTERIOR

Deep cyan light spills through the thick quartz viewport as &BIOLUMINESCENT_BLOOM drifts silently past the glass.

>> the_crush_depth | part: 1 | axis: DR_ARIS<->ELENA | a_side: north
  blocking:
    @DR_ARIS: {pilot_station} seated, tapping_gauge
    @ELENA: {sonar_station} seated, monitoring_sonar

@DR_ARIS runs his thumb across the cold condensation on the $DEPTH_TELEMETRY_GAUGE. The needle quivers past 3,200 meters.

Radio squelch hisses from the overhead speaker.

SURFACE_TENDER (V.O.)
Deep-Two, surface tender. You are through three-two-hundred. Cable tension is forty tons. Winch is holding.

DR_ARIS
Surface, Deep-Two confirms three-two-hundred. Hull seams are tight. Oxygen flow is nominal.

INSERT: the $DEPTH_TELEMETRY_GAUGE — behind the main needle, the pneumatic tank pressure indicator rests in the lower yellow threshold.

@ELENA presses her headset against her left ear.

ELENA
Aris. Hydrophone channel three is picking up a sixty-cycle pulse. Directly below our keel.

>> the_benthic_bloom | part: 2 | axis: DR_ARIS<->ELENA | a_side: north
  blocking:
    @DR_ARIS: {pilot_station} seated, checking_viewport
    @ELENA: {sonar_station} seated, adjusting_gain

The porthole fills with sudden radiant light as &BIOLUMINESCENT_BLOOM ignites outside the glass, illuminating @ELENA's face in vivid cyan.

ELENA
It's not scattered biological noise. The pulse is rhythmic. Three-point-four seconds between bursts.

INSERT: the $SONAR_HYDROPHONE_SCREEN — concentric amber rings pulse outward from a solid mass resting on the trench floor.

DR_ARIS
Trench floor should be muddy silt. That sonar return is reflecting off solid non-porous alloy.

SURFACE_TENDER (V.O.)
Deep-Two... swell is building on... swell four meters... cable strain...

>> the_tether_severance | part: 3 | axis: DR_ARIS<->ELENA | a_side: north
  blocking:
    @DR_ARIS: {pilot_station} seated, reaching_for_valve
    @ELENA: {sonar_station} seated, logging_signal

A violent shudder GROANS through the steel hull. The sphere drops thirty meters in a sudden vertical plummet.

The radio squeals into deafening white noise, then falls completely dead.

ELENA
Tether winch broke. We're in free descent!

@DR_ARIS places both hands on the $EMERGENCY_BALLAST_VALVE.

DR_ARIS
Pneumatic line is down to ninety PSI. If I dump the lead ballast now, we blow the tanks and surface blind.

ELENA
Wait, Aris! Look at the porthole!

>> the_abyss_floor | part: 4 | axis: DR_ARIS<->ELENA | a_side: north
  blocking:
    @DR_ARIS: {pilot_station} seated, gazing_out
    @ELENA: {sonar_station} seated, staring_at_porthole

Through the quartz glass, the bottom of the Mariana Trench rises into the floodlights.

Lying in the silt is an immense, geometric titanium arch, humming with the identical sixty-cycle pulse shown on the $SONAR_HYDROPHONE_SCREEN.

DR_ARIS
Let the ballast hold, Elena. We're where we need to be.

@DR_ARIS releases the $EMERGENCY_BALLAST_VALVE. The sphere settles gently into the seabed dust as cyan light engulfs the cabin.

> FADE OUT.
