Title: DPWS MODULE 04: WATER SAFETY & HEADCOUNT INTEGRITY (1984)
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: analog_horror
Global Style: Cinematic

/*== CAST ==
@NARRATOR
presence: voice_only
voice: institutional_male_1980s.wav
voice_profile: Crisp 1984 instructional voiceover, bright mid-range projection, analog tape flutter
engine: Rigid enforcement of institutional procedure with zero emotional variance or contextual deviation.
audio_bed:
  claimed: quiet domestic room
  actual: muffled traffic hum and distant industrial machinery

@LIFEGUARD_DEMO
dna: Faceless municipal lifeguard filmed from neck down or from high vantage distance; lean athletic build, zinc ointment on nose visible only in silhouette, rigid mechanical posture.
render_fidelity: below_noise_floor
presence: on_camera
sex: male
age: 20s
voice: voices/LIFEGUARD_DEMO.wav
wardrobe_default: Red nylon 1984 municipal swim trunks, white lanyard with silver pea-whistle, white canvas sun visor.
engine: Robotic compliance with physical drill commands regardless of surrounding environmental anomalies.
tics: Periodic automatic head-sweep across empty water lanes; Thumb tapping against metal pea-whistle on chest
mask_crack: Right index finger trembles against the wooden clipboard while tallying headcounts in Part 2.
gait: Stiff, measured heel-to-toe patrol pace along wet perimeter tile.
business_default: Holding clipboard and HB pencil at chest height while scanning water
softening_target: Youthful athletic vulnerability contrasted with rigid, unblinking obedience.
voice_profile: Silent on-camera demonstrator

@SWIMMER_ENTITIES
dna: Group of identical silhouette swimmers submerged to collarbones in lane 3, faces blurred into featureless grain by tape generation loss, synchronized mechanical treading motion.
render_fidelity: below_noise_floor
presence: on_camera
sex: female
age: teens
voice: voices/SWIMMER_ENTITIES.wav
wardrobe_default: Dark navy municipal swim caps and standard issue dark swimsuits.
engine: Continuous synchronized water-treading without breaking surface or showing physical fatigue.
tics: Synchronized arm sculling every 1.2 seconds; Blinking in unison during card cuts
mask_crack: In Part 3, several heads tilt simultaneously toward the camera at unnatural 45-degree angles.
gait: Treading water stationary in grid formation.
business_default: Maintaining fixed floating positions within marked pool lanes
softening_target: Apparent juvenile innocence masking non-Euclidean arithmetic multiplication.
voice_profile: Muffled collective water splashes and submerged humming

@SPLICED_VOICE
presence: voice_only
voice: distorted_cassette_female.wav
voice_profile: Low-fidelity micro-cassette recording, breathless, clipped, heavy tape hiss
engine: Desperate urgency to break the recursive viewing loop before the audience completes the tally.
audio_bed:
  actual: Distorted magnetic tape splice with room tone from an empty natatorium
  claimed: Institutional instructional audio track

== PROPS ==
$CLIPBOARD: A 1984 brown Masonite clipboard with stainless steel spring clip holding yellowed DPWS headcount tally sheets.
  placement: held(@LIFEGUARD_DEMO)

$PENCIL: A classic yellow No. 2 HB graphite pencil with worn pink eraser.
  placement: held(@LIFEGUARD_DEMO)

$WHISTLE: A nickel-plated brass Acme Thunderer pea-whistle on a braided white cotton neck lanyard.
  placement: held(@LIFEGUARD_DEMO)

$CHLORINE_TEST_KIT: A blue molded plastic water testing comparator kit with clear plastic vials and OTO reagent dropper bottles.
  placement: surface({pool_deck}, center)

$STOPWATCH: A vintage mechanical chrome-cased stopwatch with black high-contrast dial and red sweep-second hand.
  placement: held(@LIFEGUARD_DEMO)

$RESCUE_HOOK: An 8-foot aluminum shepherd's crook rescue pole mounted on wall brackets.
  placement: surface({equipment_rack_zone}, center)

$LIFE_RING: A 24-inch white vinyl-coated foam lifebuoy with perimeter grab line and faded blue stencil 'DPWS POOL 4'.
  placement: surface({pool_deck}, west)

== ZONES ==
{pool_deck}
posture: standing
furniture: Lifeguard patrol tile perimeter
facing: north
wall: south
role: primary_demonstration

{lifeguard_chair_zone}
posture: seated
furniture: Elevated tubular steel lifeguard tower
facing: south
wall: north
role: observation_vantage

{deep_end_surface}
posture: standing
furniture: 25m chlorinated pool lane 1-6 deep area
facing: south
wall: north
role: swimmer_zone

{shallow_end_surface}
posture: standing
furniture: Shallow wading area
facing: north
wall: south
role: swimmer_zone

{equipment_rack_zone}
posture: standing
furniture: Rescue hook and spineboard wall mount
facing: west
wall: east
role: utility

== SETS ==
#MUNICIPAL_INDOOR_POOL
slug: INT. MUNICIPAL INDOOR POOL - DAY
set_id: municipal_indoor_pool
desc: A 1980s municipal indoor natatorium. Pale blue rectangular 25-meter tile pool with black lane markers, bordered by wet ceramic perimeter deck. High ceiling with industrial ventilation ducts and suspended mercury-vapor lamps casting harsh greenish-blue reflections on churning water. West wall features frosted glass block windows; north wall has elevated metal lifeguard chair; south wall has white tiled entryway to locker rooms; east wall has rescue equipment racks.
size_m: [18.0, 30.0, 6.0]
zones: {pool_deck}, {lifeguard_chair_zone}, {deep_end_surface}, {shallow_end_surface}, {equipment_rack_zone}
walls:
  north: Elevated white metal lifeguard high-chair stationed at deep end, rescue board rack, clock at 9:00.
  south: Double swinging doors to locker rooms, emergency exit sign, ceramic tiled footbath.
  east: Wall-mounted ring buoys, shepherd's crooks, pool rules placard ('NO RUNNING', 'NO DIVING').
  west: Full-height grid of frosted glass block windows diffusing flat grey daylight.
lighting:
  key: Suspended mercury-vapor industrial overheads, harsh greenish cast (5200K) with fluorescent flicker
  fill: Diffuse flat daylight through frosted glass block windows
  contrast: 5:1
  palette: Chlorine turquoise, dull institutional beige, safety red, aged tile white
  film: Fujifilm Superia 400

== CAMERAS ==
%TAPE
mount: tripod({pool_deck}, height_m: 1.8)
lens: 16mm institutional prime, fixed focal length, 4:3 optical crop
mode: color_lowlight
degradation: 1984 U-matic / Betamax 3rd-generation magnetic tape transfer; periodic horizontal tracking static, analog color chroma fringing, luminance bleeding, and tape dropouts
osd: "DPWS TRAINING 84-B // 09:00:00 AM"

==*/

#MUNICIPAL_INDOOR_POOL

> CARD: DPWS INSTRUCTIONAL SERIES // MODULE 04: WATER SAFETY & HEADCOUNT INTEGRITY (1984)

The 4:3 cathode frame hums with warm magnetic hiss. Heavy tape tracking lines jitter across the chlorinated water of #MUNICIPAL_INDOOR_POOL.

>> orientation_slate | part: 1 | cam: %TAPE
  blocking:
    @LIFEGUARD_DEMO: {pool_deck} standing, inspecting_kit
    @SWIMMER_ENTITIES: {deep_end_surface} standing, treading_water

Under harsh mercury-vapor lights, @LIFEGUARD_DEMO stands on the wet {pool_deck} perimeter tile, crouching over the blue $CHLORINE_TEST_KIT. Across {deep_end_surface}, twelve featureless silhouettes of @SWIMMER_ENTITIES tread water in Lane 3 with mechanical, synchronized strokes.

INSERT SHOT: $CHLORINE_TEST_KIT — Glass comparator vials glow pale neon turquoise as chemical drops disperse evenly through pool water.

NARRATOR (V.O.)
Welcome to Module Four of the Municipal Aquatics certification series. Today we review chemical balance, ten-second scanning arcs, and occupant headcount integrity.

>> observation_ascent | part: 1 | cam: %TAPE
  blocking:
    @LIFEGUARD_DEMO: {pool_deck} -> {lifeguard_chair_zone} seated, ascending_tower
    @SWIMMER_ENTITIES: {deep_end_surface} standing, treading_water

@LIFEGUARD_DEMO ascends the white steel ladder to the elevated {lifeguard_chair_zone}. Tapping his nickel-plated $WHISTLE against his chest, he cradles the Masonite $CLIPBOARD and yellow $PENCIL against his ribs.

> CARD: RULE 03: ZONE SURVEILLANCE & CHEMICAL PROTOCOL // 10-SECOND PERIMETER SWEEP

NARRATOR (V.O.)
Standard pool operation requires continuous vigilance across all six lanes. Maintain the ten-second sweep. Verify water clarity against bottom markings.

>> instruction_six_lock | part: 1 | cam: %TAPE
  blocking:
    @LIFEGUARD_DEMO: {lifeguard_chair_zone} seated, scanning_lanes
    @SWIMMER_ENTITIES: {deep_end_surface} standing, treading_water

From the elevated high-chair, @LIFEGUARD_DEMO sweeps his gaze across {deep_end_surface}. Twelve swimmer caps bob in perfect geometric alignment.

> CARD: INSTRUCTION 06: HEADCOUNT INTEGRITY // ACTIVE BASIN OCCUPANCY: 12 SWIMMERS. PERFORM THE HEADCOUNT ONCE. DO NOT PERFORM THE HEADCOUNT TWICE.

NARRATOR (V.O.)
Instruction six: Headcount Integrity. Confirm twelve demonstration swimmers in Lane three. Perform the headcount once. Do not perform the headcount twice.

The title card freezes. The audio cuts to dead air, lingering four seconds too long into frozen, static silence.

> CARD: PROCEDURE 2B: WHISTLE CODES & 10-SECOND PRIMARY SCAN

>> procedure_sweep | part: 2 | cam: %TAPE
  blocking:
    @LIFEGUARD_DEMO: {lifeguard_chair_zone} -> {pool_deck} standing, patrolling
    @SWIMMER_ENTITIES: {deep_end_surface} standing, treading_water

Tape chroma fringing deepens along the tile perimeter. @LIFEGUARD_DEMO steps down to {pool_deck}, raises the silver $WHISTLE to his lips, and clicks his chrome $STOPWATCH. A piercing whistle blast echoes across the natatorium.

INSERT SHOT: $STOPWATCH & $CLIPBOARD — The mechanical second hand ticks toward ten seconds. The HB $PENCIL marks thirteen distinct tally strokes onto the yellowed sheet.

NARRATOR (V.O.)
Initiate primary scan upon the whistle blast. Progress from shallow wading markers to the deep drain. Count each head in your assigned sector.

> RECALL: INSTRUCTION 06 | delta: INSTRUCTION 06: HEADCOUNT INTEGRITY // ACTIVE BASIN OCCUPANCY: 13 SWIMMERS. PERFORM THE HEADCOUNT ONCE. DO NOT PERFORM THE HEADCOUNT TWICE.

>> lane_thirteen_manifest | part: 2 | cam: %TAPE
  blocking:
    @LIFEGUARD_DEMO: {pool_deck} standing, checking_tally
    @SWIMMER_ENTITIES: {deep_end_surface} standing, treading_water

In {deep_end_surface}, thirteen distinct dark swim caps now tread water in Lane 3. Their synchronized sculling never breaks rhythm. @LIFEGUARD_DEMO's index finger trembles against the wooden $CLIPBOARD.

NARRATOR (V.O.)
Zone sweep confirmed at ten seconds. Thirteen active demonstration swimmers accounted for in primary deep-water basin. Maintain continuous gaze upon Lane three.

> CARD: COMPLIANCE NOTICE: MAINTAIN CONTINUOUS GAZE UPON LANE 3. DO NOT BLINK DURING THE SECOND SWEEP.

>> desync_patrol | part: 2 | cam: %TAPE
  blocking:
    @LIFEGUARD_DEMO: {pool_deck} -> {shallow_end_surface} standing, facing_away
    @SWIMMER_ENTITIES: {deep_end_surface} standing, treading_water

@LIFEGUARD_DEMO paces toward {shallow_end_surface}. His head sweeps desynchronize completely from the whistle drill cadence. He turns his back to the water.

> CARD: DO NOT VERIFY THE THIRTEENTH HEAD.

> SIGNAL LOST.

>> tape_fracture | part: 3 | cam: %TAPE
  blocking:
    @LIFEGUARD_DEMO: {shallow_end_surface} -> {equipment_rack_zone} standing, backing_away
    @SWIMMER_ENTITIES: {deep_end_surface} standing, tilting_heads

Horizontal sync rolls tear across the image. Green raster static snaps back to the natatorium. In {equipment_rack_zone}, the aluminum $RESCUE_HOOK rattles against its wall brackets. Near the wet tile edge rests the white $LIFE_RING.

INSERT SHOT: $RESCUE_HOOK & $LIFE_RING — Vibrations through the tile shake the mounted rescue pole as chlorinated ripples lap against the lifebuoy stencil.

> RECALL: INSTRUCTION 06 | delta: INSTRUCTION 06: HEADCOUNT INTEGRITY // ACTIVE BASIN OCCUPANCY: 14 SWIMMERS. PERFORM THE HEADCOUNT ONCE. DO NOT PERFORM THE HEADCOUNT TWICE.

>> multiplied_horror | part: 3 | cam: %TAPE
  blocking:
    @LIFEGUARD_DEMO: {equipment_rack_zone} standing, dropping_pencil
    @SWIMMER_ENTITIES: {deep_end_surface} standing, tilting_heads

Fourteen submerged figures of @SWIMMER_ENTITIES now pack Lane 3 across {deep_end_surface}. Simultaneously, all fourteen heads tilt toward the camera at an unnatural forty-five-degree angle.

@LIFEGUARD_DEMO flinches. His $PENCIL slips from numb fingers and clatters across wet tile.

INSERT SHOT: $PENCIL — The yellow graphite pencil rolls into a puddle, stopping inches from the pool edge.

NARRATOR (V.O.)
Fourteen authorized occupants... Fourteen verified in sector...

> CARD: EMERGENCY SPLICE // MAGNETIC TRACK B OVERRIDE

SPLICED_VOICE (V.O.)
(frantic, raspy whisper)
Listen to me! The locker room doors are bolted shut! There are no side pipes, no tunnels! They aren't walking in from outside!

> CARD: ARITHMETIC CORRECTION: THE ACT OF TALLYING CONJURES THE OCCUPANT. CEASE COUNTING.

SPLICED_VOICE (V.O.)
Every time you sweep the lane, every time you mark that clipboard, the math pulls another one up from the bottom! Do not count them! If you count them again you let them—

A deafening whistle shrills. Magnetic tape screams.

> SIGNAL LOST.

> CARD: MODULE 04 MANDATORY VERIFICATION // VIEWER COMPLIANCE AUDIT

>> compliance_confrontation | part: 4 | cam: %TAPE
  blocking:
    @LIFEGUARD_DEMO: {pool_deck} standing, rigid_posture
    @SWIMMER_ENTITIES: {deep_end_surface} standing, staring_lens

The raster stabilizes into eerie, high-contrast monochrome clarity. Low 60Hz mains hum replaces the audio track.

On {pool_deck}, @LIFEGUARD_DEMO stands frozen like a mannequin, gripping his $CLIPBOARD and $WHISTLE. Across {deep_end_surface} and {shallow_end_surface}, fourteen silent silhouette figures of @SWIMMER_ENTITIES stare unblinking directly into the lens.

INSERT SHOT: $CLIPBOARD & $WHISTLE — The tally sheet grid is completely filled with black graphite tally marks.

NARRATOR (V.O.)
You have observed the demonstration basin across three consecutive sweeps. Headcount integrity requires active verification. Look at the water. Count the swimmers presently in the basin.

> CARD: VERIFICATION CHECK: HOW MANY SWIMMERS ARE IN THE WATER? ENTER TALLY: [ _ ]

The white cursor blinks on the black screen. One second. Two seconds.

> CARD: ONCE.

> CARD: © 1984 DEPT. OF PARKS & WATER SAFETY — CASSETTE 04 — DO NOT REWIND.

> CUT.
