Title: LIGHT-MINUTES
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: space_capsule
Global Style: Cinematic

/*== CAST ==
@VALERIE
dna: Lean, focused solo astronaut in her late 30s with sweat-beaded temples, determined hazel eyes behind a gold-tinted polycarbonate visor, tight jaw, hair pulled into a severe dark flight cap beneath an IVA pressurized helmet. Restrained, hyper-disciplined posture locked into an angled carbon-composite acceleration couch.
presence: on_camera
sex: female
age: 30s
voice: Low-register, crisp cadence with clipped radio terminology and steady breathing that sharpens under pressure..wav
wardrobe_default: Pressurized white-and-charcoal IVA flight suit with locking ring neck collar, reflective gold visor, blue shoulder mission patches, 5-point harness webbing, and wrist telemetry cuffs.
engine: To survive and reach Earth through hyper-rational deduction and absolute trust in physical mechanics over bureaucratic ground consensus.
tics: Rhythmic tapping of gloved index finger on the throttle yoke casing; Quick, involuntary micro-glances up at the analog chronometer sweep hand every 15 seconds; Brief breath-holding when throwing high-resistance toggles
mask_crack: A sharp, ragged exhalation that fogs the lower inside lip of her gold helmet visor when Houston's voice cheerfully confirms the exact obsolete advice she already predicted.
gait: Stationary — zero locomotion. Torso and limbs rigidly strapped into the 35-degree acceleration couch; movements confined to precise, heavy-glove arm extensions to console panels and deliberate head tilts toward the viewport.
business_default: Resting right gloved hand on the twin-grip throttle yoke while gripping a china marker grease pencil against the flight kneeboard
softening_target: A small silver wedding band taped securely to the exterior wrist seam of her flight glove, gleaming under the cockpit's amber warning LED.
voice_profile: Crisp, low-register, steady cadence with clipped radio terminology that grows increasingly sharp and prophetically calm as she stops asking questions.

@HOUSTON
presence: voice_only
voice: Baritone flight controller processed through narrowband military UHF bandpass filter, subtle 60Hz hum, and squelch chirps..wav
voice_profile: Baritone, processed through narrowband military UHF bandpass filter, subtle 60Hz hum, rhythmic transmission chirps, and speed-of-light audio buffer noise.
engine: To enforce flight manual safety checklists and prevent unauthorized pilot intervention from 72 million kilometers away.
audio_bed:
  actual: Deep space RF hiss, carrier frequency hum, 8-minute speed-of-light delay buffer, and intermittent ground-station squelch chirps
  claimed: Real-time orbital tracking and mission control flight guidance from Houston CapCom

== PROPS ==
$PRIMARY_TELEMETRY_DISPLAY: Glow-etched flat CRT avionics screen displaying green vector graphics of capsule trajectory, oxidizer manifold B pressure (declining from 35.0 to 31.8 bar), and delta-V budget.
  placement: surface({main_console_zone}, center)
  role: solving_clue
  clue: true

$ANALOG_CHRONOMETER: Heavy-duty mechanical spring-wound aircraft clock with luminous green sweep hand, countdown bezel, and matte-black knurled crown.
  placement: surface({main_console_zone}, top_right)

$MANUAL_OVERRIDE_SWITCH: High-torque anodized red mechanical toggle switch protected by a spring-loaded striped yellow safety guard.
  placement: surface({breaker_overhead_zone}, center)

$FLIGHT_KNEEBOARD: Curved aluminum kneeboard strapped to Valerie's right thigh containing laminated burn trajectory charts and orbital burn scratch paper.
  placement: held(@VALERIE)

$GREASE_PENCIL: Thick black china marker grease pencil with peeling paper wrap, tethered by an elastic lanyard to the pilot kneeboard.
  placement: held(@VALERIE)

$VIEWPORT_RETICLE: Circular double-pane quartz observation viewport etched with concentric optical reticle grid markings framing distant star fields and the Martian crescent.
  placement: surface({viewport_zone}, center)

$THROTTLE_YOKE: Twin-grip molded carbon manual flight controller with push-to-talk thumb trigger and tactile detent throttle lever.
  placement: held(@VALERIE)

== ZONES ==
{couch_pilot_zone}
posture: seated
furniture: Carbon-composite acceleration pilot couch reclined at 35 degrees with 5-point harness
facing: north
wall: south
role: primary_seating

{main_console_zone}
posture: seated
furniture: Avionics instrument console with CRT monitors and flight throttle interface
facing: south
wall: north
role: flight_controls

{viewport_zone}
posture: seated
furniture: Optical quartz reticle viewport looking out to Mars and starfield
facing: north
wall: north
role: celestial_navigation

{breaker_overhead_zone}
posture: seated
furniture: Overhead electrical breaker rack and emergency toggle bus
facing: north
wall: north
role: manual_override

== SETS ==
#DEEP_SPACE_COMMAND_CAPSULE
slug: INT. DEEP SPACE COMMAND CAPSULE - NIGHT
set_id: deep_space_capsule
desc: A claustrophobic, conical deep-space return capsule cockpit (2.4m wide x 2.8m deep x 2.2m high). Packed with instrument racks, avionics consoles, amber warning annunciators, overhead circuit breakers, and a central quartz viewport facing the starfield. At the center is an inclined carbon-composite acceleration couch locking the pilot in place.
size_m: [2.4, 2.8, 2.2]
zones: {couch_pilot_zone}, {main_console_zone}, {viewport_zone}, {breaker_overhead_zone}
walls:
  north: Primary avionics instrument dash with CRT vector telemetry displays, analog gauges, master alarm panel, and a 60cm circular quartz viewport facing deep space.
  south: Pressure bulkhead hatch with docking ring mechanical locks, umbilical cable conduits, and stowed atmospheric scrubbers.
  east: Modular electronics racks, quilted thermal insulation blankets, Velcro equipment patches, and emergency oxygen reserve regulators.
  west: Auxiliary circuit breaker panel, communications transponder unit, storage lockers, and cabin pressure equalization manifold.
lighting:
  key: Cool cyan instrument console uplight across pilot visor and face
  fill: Faint amber ambient bounce from overhead emergency annunciator panel
  contrast: 5:1
  palette: Cyan CRT glow, hazardous amber, brushed titanium gray, vacuum black with starlight
  film: Fujifilm Superia 400

==*/

#DEEP_SPACE_COMMAND_CAPSULE

Cyan avionics light washes over the cramped cockpit. Through the {viewport_zone}, the red crescent of Mars glides silently across the black vacuum.

>> the_burn_check | part: 1 | axis: VALERIE<->$PRIMARY_TELEMETRY_DISPLAY | a_side: east
  blocking:
    @VALERIE: {couch_pilot_zone} seated, checking_telemetry

Strapped into {couch_pilot_zone}, @VALERIE rests her flight glove on the $THROTTLE_YOKE, her eyeline locked on the {main_console_zone}.

HOUSTON (V.O.)
Ares Return, Houston CapCom. Telemetry downlink is steady. You are sixteen minutes out from the Trans-Earth Injection window. Confirm manifold pressures nominal.

VALERIE
Houston, Ares. Copy sixteen minutes. Setting mechanical chronometer to the mark.

MCU PUSH ON: @VALERIE's hazel eyes behind the gold visor, reflecting the HUD. Her finger taps the casing of the $THROTTLE_YOKE.

INSERT: the $PRIMARY_TELEMETRY_DISPLAY — Manifold Bravo pressure drops from 35.0 to 34.6 bar. A sub-channel delta logs a cryogenic bleed: minus 0.42 bar per minute.

VALERIE
Houston, flagging an anomaly. Manifold Bravo pressure is bleeding zero point four two bar per minute. Mars eclipse chill contracted the valve seal. Four minutes to Earth, four minutes back... you won't hear this until T-minus twelve.

>> the_telemetry_drift | part: 2 | axis: VALERIE<->$PRIMARY_TELEMETRY_DISPLAY | a_side: east
  blocking:
    @VALERIE: {couch_pilot_zone} seated, calculating_trajectory

Amber warning beacons pulse across the {breaker_overhead_zone}, casting harsh flickering shadows over @VALERIE.

INSERT: the $PRIMARY_TELEMETRY_DISPLAY — Manifold Bravo drops past 31.8 bar. A red prompt flashes: 'AUTO-PURGE ARMED - FLUSH IN 240S'.

VALERIE
The flight computer thinks it's a transducer glitch. It armed an auto-purge. It's going to dump all my reaction mass.

@VALERIE unclips the $GREASE_PENCIL tethered to her leg. On the aluminum $FLIGHT_KNEEBOARD, she writes rapid orbital vectors.

HOUSTON (V.O.)
Val, Houston confirms nominal board. We calculate automated burn sequence will execute on schedule. Sit tight.

MCU PUSH ON: @VALERIE's jaw tightening. A sharp exhalation fogs the lower inside lip of her gold visor.

VALERIE
Eight minutes stale. While you're smiling at old data, Earth, the computer is preparing to vent my engine dry.

>> the_radio_delay | part: 3 | axis: VALERIE<->$MANUAL_OVERRIDE_SWITCH | a_side: east
  blocking:
    @VALERIE: {couch_pilot_zone} seated, preparing_override

Static hisses across the carrier frequency as Houston's delayed diagnostic order cuts through.

HOUSTON (V.O.)
Ares Return, we see the Bravo dip. Flight Director orders a standard five-minute automated sensor diagnostic. Do not touch manual toggles.

VALERIE
Negative, Houston. I am not running your diagnostic. By the time your next signal reaches Mars, the burn window is gone and my tanks are dry.

MCU PUSH ON: @VALERIE's eyes locking onto the {breaker_overhead_zone} with calm, prophetic resolve.

VALERIE
No transducer glitch creates concurrent pressure bleed and delta-V decay. The seal shrunk during shadow eclipse. I am cutting the telemetry umbilical.

INSERT: the $MANUAL_OVERRIDE_SWITCH — @VALERIE flips open the yellow safety guard with a sharp CLICK.

VALERIE
In eight minutes you'll panic and order an abort. In sixteen minutes, you'll receive my burn confirmation. Manual countdown begins now.

>> the_manual_insertion | part: 4 | axis: VALERIE<->$THROTTLE_YOKE | a_side: east
  blocking:
    @VALERIE: {couch_pilot_zone} seated, firing_throttle

@VALERIE looks to the {viewport_zone}. Through the $VIEWPORT_RETICLE crosshairs, she aligns the capsule with constellation Cygnus.

She reaches to the {breaker_overhead_zone} and throws the $MANUAL_OVERRIDE_SWITCH home.

Avionics shift to cyan.

INSERT: the $ANALOG_CHRONOMETER — the luminous green sweep hand hits zero.

@VALERIE grips the $THROTTLE_YOKE and pushes the lever forward.

The main engine ROARS, slamming @VALERIE back into {couch_pilot_zone} under three gravities of acceleration.

MCU PUSH ON: @VALERIE's visor. The brilliant blue curve of Earth reflects in the glass.

VALERIE
Trans-Earth Injection complete. Trajectory locked. See you in five months, Houston.

> FADE OUT.
