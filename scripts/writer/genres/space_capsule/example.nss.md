Title: PERIGEE APEX
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: space_capsule
Global Style: Cinematic

/*== CAST ==
@KIM
  dna: 30-something female astronaut, snug fire-retardant navy flight suit, tight neck ring, sweat-sheened temples, calm hyper-focused eyes behind gold-tinted helmet visor
  sex: female
  age: 30s
  voice: voices/KIM.wav
  wardrobe_default: navy flight pressure suit, white communications cap with dual earpieces, five-point restraint harness
  engine: Relies on deterministic orbital mathematics to suppress panic in extreme physical isolation
  tics: Double-taps mechanical throttle detent with thumb, swallows hard before radio transmissions
  mask_crack: Rapid shallow breathing audible in comm mic and pupils contracting when telemetry confirms trajectory decay
  gait: Stationary — locked in acceleration couch
  business_default: Flipping guarded circuit toggles, zeroing flight computer gyros
  softening_target: Professional, measured pilot cadence ("Houston, Perigee reads five-by-five")
  voice_profile: Steady, low-cadence broadcast voice over helmet comms intercom; quiet and dry

@HOUSTON_CAPCOM
  presence: voice_only
  sex: male
  age: 40s
  voice: voices/HOUSTON_CAPCOM.wav
  engine: Managing mission crisis from 200,000 kilometers away with controlled, delay-buffered institutional calm
  tics: Quirk of clearing throat before reading revised burn vectors
  mask_crack: Faltering cadence and background telemetry buzz when burn calculation error is uncovered
  voice_profile: Clipped, mid-Atlantic aerospace communicator with quindar bleeps and slight radio hiss
  audio_bed:
    claimed: Johnson Space Center flight control room — muted chatter, cooling fans, clean telemetry relay tone
    actual: delayed orbital telemetry relay with 2.4-second algorithmic echo and synthetic packet drop

== MOTIFS ==
&EARTH_HORIZON
  dna: thin curved electric-blue atmospheric limb glowing against pitch-black starfield

== PROPS ==
$TELEMETRY_DISPLAY: ruggedized monochrome green phosphor glass cockpit CRT showing vector angles, delta-V readouts, and thruster duty cycles
  role: solving_clue
  placement: surface({pilot_couch}, cockpit_dash)
$MANUAL_THROTTLE: heavy milled aluminum vernier throttle stick with red emergency solenoid release collar
  placement: surface({pilot_couch}, cockpit_dash)
$MECHANICAL_CHRONOMETER: spring-wound stainless steel aerospace stop-clock mounted with heavy brass bezel screws
  placement: surface({pilot_couch}, cockpit_dash)
$CIRCUIT_BREAKER_PANEL: overhead grid of labeled push-pull white circuit breaker plungers
  placement: surface({pilot_couch}, cockpit_dash)

== ZONES ==
{pilot_couch}
  posture: seated
  furniture: contoured acceleration couch, five-point nylon harness, dual armrest flight sticks
  facing: north
  wall: south

== SETS ==
#COMMAND_CAPSULE
  slug: INT. APOLLO-CLASS COMMAND CAPSULE - ORBIT
  set_id: convenience_store
  desc: claustrophobic hemispherical space capsule cockpit packed with wire bundles, illuminated avionics racks, and a single circular quartz viewport
  size_m: [2.5, 2.5, 2.0]
  zones: {pilot_couch}
  walls:
    north: curved instrument panel with primary CRT display and guidance computer
    south: hatch bulkhead with entry seal and pressure equalization valve
    east:  avionics rack and life support oxygen regulator panel
    west:  overhead circuit breaker array and quartz navigation viewport
  lighting:
    key:      avionics_dash_green 5200K
    fill:     viewport_earthshine 6500K
    contrast: 5:1
    palette:  phosphor green, aerospace grey, electric blue, warning amber
    film:     Kodak Vision3 500T
==*/

#COMMAND_CAPSULE

Green avionics light bathes the narrow cabin. Through the circular quartz viewport, the glowing curve of &EARTH_HORIZON slides silently past.

>> the_burn_check | part: 1 | axis: KIM<->$TELEMETRY_DISPLAY | a_side: east
  blocking:
    @KIM: {pilot_couch} seated, checking_telemetry

@KIM rests her gloved fingers on the $MANUAL_THROTTLE, eyes locked on the $TELEMETRY_DISPLAY.

The radio crackles with a sharp quindar bleep.

HOUSTON_CAPCOM (V.O.)
Perigee, Houston. We show retro-burn delta-V locked at four hundred meters per second. Confirm manual arm sequence.

KIM
Houston, Perigee confirms four hundred on the primary. Chronometer syncs on mark.

INSERT: the $TELEMETRY_DISPLAY — under the primary vector line, a sub-channel delta reads '-14.2 m/s' in slow amber flash.

@KIM's thumb double-taps the collar of the $MANUAL_THROTTLE.

>> the_telemetry_drift | part: 2 | axis: KIM<->$TELEMETRY_DISPLAY | a_side: east
  blocking:
    @KIM: {pilot_couch} seated, flipping_switches

The amber warning strobe on the $CIRCUIT_BREAKER_PANEL flashes twice, casting harsh shadows across @KIM's visor.

KIM
Houston, flight computer is showing negative fourteen meters per second off nominal on thruster bank Bravo. We are drifting high.

A three-second wash of static.

HOUSTON_CAPCOM (V.O.)
Telemetry reads nominal on the ground, Perigee. Disregard onboard warning. Proceed with automated ignition.

@KIM reaches up to the $CIRCUIT_BREAKER_PANEL and firmly pulls breaker seven with a sharp SNAP.

KIM
Negative, Houston. Board is showing RCS Bravo solenoid stuck open. Ground is reading stale telemetry.

>> the_radio_delay | part: 3 | axis: KIM<->$TELEMETRY_DISPLAY | a_side: east
  blocking:
    @KIM: {pilot_couch} seated, locking_harness

@KIM tightens the shoulder restraints of {pilot_couch}, leaning toward the $MECHANICAL_CHRONOMETER.

The voice of @HOUSTON_CAPCOM cuts through, but beneath it, the 2.4-second relay echo loops back with zero delay.

HOUSTON_CAPCOM (V.O.)
Perigee, maintain automated program. Do not switch to manual guidance.

@KIM stares at the $TELEMETRY_DISPLAY. The echo wasn't bounced from Houston; it was synthesized by the onboard flight buffer to mask loss of ground comms.

KIM
Houston didn't send that vector. You're running the contingency loop.

>> the_manual_insertion | part: 4 | axis: KIM<->$TELEMETRY_DISPLAY | a_side: east
  blocking:
    @KIM: {pilot_couch} seated, gripping_throttle

@KIM slaps the comm master toggle down, cutting the false relay dead.

She grabs the $MANUAL_THROTTLE, aligns the crosshairs on the $TELEMETRY_DISPLAY with &EARTH_HORIZON, and twists the throttle hard.

INSERT: the $MECHANICAL_CHRONOMETER — the second hand sweeps past zero.

The main retro-engine ROARS through the hull, slamming @KIM back into the couch as the blue curve of Earth rises into view.

> FADE OUT.
