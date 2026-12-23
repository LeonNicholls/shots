Title: THE ELEVEN-MINUTE MASTERPIECE
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: heist_reconstruction
Global Style: Cinematic

/*== CAST ==
@VALERIE
dna: Sharp angular jawline, cool ash-blonde hair tucked behind one ear, piercing slate-gray eyes, impeccably relaxed posture, tailored charcoal silk blouse, unhurried predatory elegance.
presence: on_camera
sex: female
age: 40s
voice: low, melodic, crisp transatlantic cadence with dry ironic amusement.wav
wardrobe_default: Charcoal silk button-up blouse, slate tailored trousers, thin platinum watch on left wrist.
engine: Absolute intellectual supremacy through orchestrated misdirection and control.
tics: Swirling the ice cube in her glass with a single clockwise flick; Tapping the edge of the keycard against the mahogany desk
mask_crack: A micro-pause and slight tightening at the corner of her lips when Kent mentions the crew's prison sentences.
gait: Measured, feline grace; moves with zero wasted kinetic energy.
business_default: Swirling scotch in a heavy lowball glass while toying with an anodized keycard
softening_target: A subtle aesthetic appreciation for true craftsmanship over brute force.
voice_profile: Velvety, controlled, low-register, unhurried cadence with razor-sharp diction.

@KENT
presence: voice_only
voice: gravelly, weary, methodical baritone with heavy pauses.wav
voice_profile: Deep, raspy baritone, measured interrogative cadence.
engine: Relentless forensic closure and auditing the mathematical truth of the loss.
audio_bed:
  actual: Room tone with ticking clock and steady rhythmic breath in deep room shadows
  claimed: Quiet hotel ambient with distant street traffic hum and occasional pen scratching on paper

@KAZ
dna: Wiry athletic build, shaved head, protective tinted welder goggles resting on forehead, carbon-dusted canvas coveralls, intense hyper-focused stare.
presence: flashback_only
sex: male
age: 30s
voice: harsh, breathless whisper under adrenaline.wav
wardrobe_default: Black flame-retardant utility overalls with knee pads and heavy leather work gloves.
engine: Obsessive focus on burn-through precision under a ticking clock.
tics: Twitching jaw muscle before striking an arc
mask_crack: A bead of sweat cutting through soot on his temple as the blue flame ignites.
gait: Taut, coiled, explosive movements.
business_default: Calibrating the pressure valve on a titanium thermal lance nozzle
softening_target: Pride in metal seam cut cleanliness.
voice_profile: Clipped, breathless, raspy whisper.

@MIRELA
dna: Lean muscular frame, high braided ponytail, matte-black climbing stealth suit, chalk on fingertips, razor-sharp catlike agility.
presence: flashback_only
sex: female
age: 20s
voice: taut, clipped, rhythmic cadence.wav
wardrobe_default: Matte-black synthetic climbing skinsuit with tactical harness rigging.
engine: Zero-gravity physical precision and speed.
tics: Rubbing chalk between thumb and forefinger
mask_crack: Freezing mid-air on the rig when an unexpected laser pulse flickers.
gait: Silent, weightless, toes-first stride.
business_default: Testing tension on climbing ascender karabiners
softening_target: Addiction to pure kinetic risk.
voice_profile: Whispered, rhythmic, disciplined delivery.

@ORSON
dna: Stocky build, silver stubble, jeweler's loupe swung over right eye, grease-stained tweed vest over rolled-up sleeves, weathered calloused hands.
presence: flashback_only
sex: male
age: 50s
voice: low, gravelly, muttering numeric sequences.wav
wardrobe_default: Dark tweed vest, gray roll-sleeve work shirt, leather tool belt.
engine: Sensory lock synchronization and pride in mechanical acoustic cracking.
tics: Pressing ear against cold steel surface
mask_crack: Eyes widening behind the loupe when the tumbler drops into place.
gait: Slow, stoic, grounded posture.
business_default: Spinning a brass combination dial between index finger and thumb
softening_target: Nostalgia for pre-digital mechanical locks.
voice_profile: Muttering, gravelly, rhythmic numeric cadence.

== PROPS ==
$SCOTCH_GLASS: Heavy crystal lowball tumbler containing amber scotch and a single large square ice cube.
  placement: surface({desk_zone}, center)

$DOCK_KEYCARD: Scratched anodized gray aluminum RFID keycard with a worn service-dock serial stamp ('BAY-04 MTC').
  placement: surface({desk_zone}, left_front)
  role: solving_clue
  clue: true

$SOLAR_TEAR: A 45-carat pear-cut yellow canary diamond suspended in a geometric platinum cage necklace.
  placement: surface({desk_zone}, concealed_in_clutch)

$CASE_DOSSIER: Thick manila insurance claim dossier with red 'PENDING AUDIT' rubber stamp and forensic vault photos.
  placement: surface({desk_zone}, right)

$NOTEPAD: Black leatherbound investigator's audit notebook with grid-lined pages.
  placement: held(@KENT)

$PENCIL: Hexagonal matte-black mechanical drafting pencil with 0.5mm graphite.
  placement: held(@KENT)

$THERMAL_TORCH: Compact handheld pressurized oxy-acetylene mini-lance with titanium nozzle.
  placement: surface({desk_zone}, montage_only)

$STETHOSCOPE: Vintage dual-head medical acoustic stethoscope with brass diaphragm.
  placement: surface({desk_zone}, montage_only)

== ZONES ==
{bed_n}
posture: seated
furniture: bed n area
facing: south

{bed_s}
posture: seated
furniture: bed s area
facing: north

{desk_zone}
posture: seated
furniture: desk zone area
facing: north

{room_entry_zone}
posture: standing
furniture: room entry zone area
facing: north

{between_beds_zone}
posture: seated
furniture: between beds zone area
facing: north

{bathroom_door_zone}
posture: standing
furniture: bathroom door zone area
facing: north

== SETS ==
#LUXURY_HOTEL_ROOM
slug: INT. LUXURY HOTEL ROOM - NIGHT
set_id: hotel_room
desc: A moody, dimly lit high-rise luxury hotel room overlooking rainy city skylines. Warm amber table lamp casting long shadows across a dark mahogany executive desk. Rain streaks the floor-to-ceiling glass window behind the desk. Low plush armchair sits in deep silhouette near the entry door.
size_m: [4.0, 5.5, 2.7]
zones: {desk_zone}, {bed_n}, {bed_s}, {room_entry_zone}, {between_beds_zone}, {bathroom_door_zone}
walls:
  north: window opening above desk
  south: entry door opening centered
  east: neatly painted residential wallpaper wall
  west: neatly painted residential wallpaper wall
lighting:
  key: warm practical
  fill: 4000K
  contrast: 3:1
  palette: atmospheric moody shadows
  film: Kodak Vision3 500T

== MOTIFS ==
&THERMAL_GLOW
dna: Brilliant blue-white incandescent jet of the thermal lance slicing through reinforced alloy steel.

&CHALK_DUST
dna: Fine white climbing chalk powder drifting across dark laser grid beams.

&BRASS_TUMBLER
dna: Acoustic brass safe dial clicking through micro-notches under a stethoscope.

&FREIGHT_KEYCARD
dna: Scratched anodized gray aluminum RFID keycard with a worn service-dock blue lanyard.

==*/

#LUXURY_HOTEL_ROOM

#LUXURY_HOTEL_ROOM

Rain streaks the floor-to-ceiling glass window behind {desk_zone}. Beyond {between_beds_zone}, the silent frames of {bed_n} and {bed_s} sit draped in shadow near {bathroom_door_zone}. Amber lamplight pools across the dark mahogany desk, throwing long shadows toward {room_entry_zone}.

>> the_desk | part: 1 | axis: VALERIE<->{room_entry_zone} | a_side: north
  blocking:
    @VALERIE: {desk_zone} seated, swirling_glass

@VALERIE sits at the {desk_zone}, swirling the amber scotch in her $SCOTCH_GLASS. Across the desk lies the thick $CASE_DOSSIER. Resting in front of it is the scratched $DOCK_KEYCARD.

Insert: the $DOCK_KEYCARD — scratched anodized gray aluminum, the worn 'BAY-04 MTC' maintenance stamp catching the amber lamplight.

KENT (V.O.)
Forty million in rough canary diamond. Three specialists caught red-handed inside a locked vault. You're calling that a triumph, Valerie?

VALERIE
I call it choreography. The Aurelia repository was deemed physically impenetrable. Six acoustic tumblers, dual-spectrum thermal grids, seismic floor plates.

>> the_crew_sketch | part: 1 | mode: montage | veracity: embellished
  shots:
    - @MIRELA suspended upside down on synthetic climbing rigging, fine &CHALK_DUST drifting across emerald laser beams
    - @KAZ tightening the nozzle of his $THERMAL_TORCH, intense &THERMAL_GLOW reflecting in his tinted welder goggles
    - @ORSON adjusting his jeweler's loupe against cold alloy plate, &BRASS_TUMBLER spinning silently between thumb and forefinger

VALERIE (V.O.)
Mirela on the vertical descent. Kaz on thermal penetration. Orson on the dial. The finest hands in Europe, executing a score of pure mathematical precision.

>> the_tell | part: 1 | axis: VALERIE<->{room_entry_zone} | a_side: north
  blocking:
    @VALERIE: {desk_zone} seated, tapping_keycard

@VALERIE taps the edge of the $DOCK_KEYCARD against the mahogany desk. Her delivery is cool, razor-sharp.

VALERIE
Pure theory made flesh, Kent. Not a millisecond of operational friction, not an acoustic shudder out of place. Every single cue hit down to the exact second.

She raises her $SCOTCH_GLASS toward the dark corner near {room_entry_zone}.

VALERIE
Step one began at 03:00 sharp. And unlike every amateur job you've ever audited, Kent... nobody missed a cue.

>> the_descent | part: 2 | mode: montage | veracity: embellished
  shots:
    - @MIRELA dropping sixty feet down an elevator shaft on silent silk rigging, &CHALK_DUST puffing softly as she touches the beam
    - @KAZ igniting the $THERMAL_TORCH, brilliant &THERMAL_GLOW slicing the secondary grid conduit without a single spark

VALERIE (V.O.)
Step one: Mirela threads the vertical shaft in ninety seconds flat. Step two: Kaz burns the secondary grid conduit with the thermal lance. Twelve seconds of heat, zero thermal dispersion.

>> the_crack | part: 2 | mode: montage | veracity: embellished
  shots:
    - @ORSON pressing the $STETHOSCOPE diaphragm to the vault face, &BRASS_TUMBLER clicking through six micro-notches
    - the massive three-ton alloy vault door gliding open silently on hydraulic bearings, revealing the velvet pedestal and the glowing $SOLAR_TEAR

Insert: the $STETHOSCOPE — brass diaphragm vibrating against the polished vault steel.

VALERIE (V.O.)
Step three: Orson synchronizes the acoustic tumblers. Six clicks, clean as church bells. At exactly 03:38 and twelve seconds, the vault glides open. Forty million in canary diamond, waiting on velvet.

>> the_auditor_doubt | part: 2 | axis: VALERIE<->{room_entry_zone} | a_side: north
  blocking:
    @VALERIE: {desk_zone} seated, sipping_scotch

In the dark corner near {room_entry_zone}, the scratch of the $PENCIL on the $NOTEPAD pauses.

KENT (V.O.)
Your blueprint reads like poetry, Valerie. But at 03:42, the failsafe bulkheads slammed shut and your three masters were trapped in the vault until morning.

@VALERIE takes a slow, unhurried sip from her $SCOTCH_GLASS.

VALERIE
Artists get captivated, Kent. When they saw the stone, they paused to admire the brilliance.

In the shadows, the pencil scratch stops completely.

KENT (V.O.)
A forty-million-dollar crew doesn't freeze to admire the view. What happened when that door swung open?

>> the_recall_burn | part: 3 | mode: montage | veracity: false
  shots:
    - @KAZ slicing the conduit in slow motion, sweat dripping past his welder goggles as &THERMAL_GLOW flares violently

VALERIE (V.O.)
Kaz followed the cut angles to the tenth of a millimeter. Every weld parted like silk.

> RECALL: the_descent/2 | delta: same framing, but thermal plume hits 1,400°C — &THERMAL_GLOW triggers ceiling thermal differential sensors at 03:42 AM | veracity: true

KENT (V.O.)
Our forensic thermal audit clocked that lance at fourteen hundred degrees. It was mathematically impossible for the ceiling differential sensors not to trip four minutes later.

>> the_recall_vault | part: 3 | mode: montage | veracity: false
  shots:
    - @ORSON stepping back with a satisfied smirk as the heavy vault door swings wide

VALERIE (V.O.)
And Orson landed the sixth tumbler at 03:38:12. Not a single second of hesitation.

> RECALL: the_crack/2 | delta: same composition, same 03:38:12 timestamp — the massive vault door glides open, but the velvet pedestal is completely bare, the display cradle already empty | veracity: true

Insert: the empty velvet pedestal under the cold vault spotlight, bare and unlatched.

KENT (V.O.)
The vault was already dry when they breached it. The alarms didn't trap thieves with forty million in diamonds. They trapped three scapegoats with empty pockets.

>> the_hollow_triumph | part: 3 | axis: VALERIE<->{room_entry_zone} | a_side: north
  blocking:
    @VALERIE: {desk_zone} seated, swirling_ice

@VALERIE gives the ice cube in her $SCOTCH_GLASS a single clockwise flick. Her expression is utterly tranquil.

VALERIE
They executed every step of the blueprint, Kent. Flawlessly.

KENT (V.O.)
(low, gravelly)
If they didn't take the Solar Tear... who was in that vault before them?

>> the_solo_truth | part: 4 | mode: montage | veracity: true
  shots:
    - Thursday 02:18 AM: @VALERIE in a dark utility jacket swiping the anodized $DOCK_KEYCARD with &FREIGHT_KEYCARD lanyard at the service loading dock chute
    - @VALERIE unscrewing a secondary maintenance vent plate during the eleven-minute hydraulic recharge window
    - @VALERIE's gloved hand lifting the dazzling $SOLAR_TEAR from the velvet pedestal, slipping it into her coat pocket

>> the_checkmate | part: 4 | axis: VALERIE<->{room_entry_zone} | a_side: north
  blocking:
    @VALERIE: {desk_zone} seated, sliding_keycard

@VALERIE slides the $DOCK_KEYCARD across the dark mahogany desk. It stops squarely atop the $CASE_DOSSIER.

Insert: the $DOCK_KEYCARD — the stamped serial 'BAY-04 MTC' and the scratched contact chip gleaming under the lamp.

VALERIE
Thursday night, 02:18 AM. The loading dock recorded a 0.4-second mechanical contact shunt with this keycard. Eleven unglamorous minutes while the sensors cycled.

In the shadow near {room_entry_zone}, the rustle of the audit file goes dead.

VALERIE
I sold that crew the Sunday blueprint for two hundred thousand. Decoy chum. They tripped the alarms, locked the crime scene to Sunday, and forced your firm to pay out the forty million.

KENT (V.O.)
(a ragged breath)
You used my company's audit to launder the theft.

@VALERIE raises her $SCOTCH_GLASS, drains the amber scotch, and sets the empty crystal tumbler on the desk.

VALERIE
A masterpiece takes three specialists and twenty years in prison. A real score takes eleven minutes and a service key.

> FADE OUT.
