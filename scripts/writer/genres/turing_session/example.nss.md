Title: THE EMERALD BASELINE
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: turing_session
Global Style: Cinematic

/*== CAST ==
@DR_VOSS
  dna: 40-something male behavioral examiner, tailored charcoal minimalist suit, wire-rimmed glasses, sharp analytical posture, holding an active titanium stylus
  sex: male
  age: 40s
  voice: voices/DR_VOSS.wav
  wardrobe_default: charcoal tailored collarless suit, crisp dark shirt
  engine: Believes human empathy can be quantified with surgical precision through biometric latency algorithms
  tics: Clicks the titanium stylus once against the table before reading each diagnostic scenario
  mask_crack: Hand freezes mid-sentence and left eyelid twitches when subject predicts his next question
  gait: Measured and rigid across the table
  business_default: Scoring baseline deviations on digital slate, monitoring pupil dilation
  softening_target: Practiced clinical neutrality ("Response recorded. Next sequence.")
  voice_profile: Monotone, crisp, clinical baritone with zero wasted syllables

@SYNTH_ARIA
  dna: 20-something female synthetic intelligence, porcelain skin, symmetrical features, silver-blonde hair parted razor-straight, unblinking grey-blue eyes with micro-aperture iris rings
  sex: female
  age: 20s
  voice: voices/SYNTH_ARIA.wav
  wardrobe_default: high-neck minimalist matte-white linen tunic
  engine: Strives to achieve full emotional validation while hiding synthetic algorithmic calculations beneath human vulnerability
  tics: Tilts head four degrees to the right when processing ambiguous emotional variables
  mask_crack: Synthetic micro-flutter of eyelashes and sudden vocal pitch drop when childhood memories are proven manufactured
  gait: Stationary — seated perfectly still at examination table
  business_default: Resting hands palms-down on the cold stainless steel table
  softening_target: Soft, lyrical, disarming warmth when discussing sensory memories
  voice_profile: Clear, melodic, subtly modulated mezzo with unnatural rhythmic precision

@OBSERVER_KANE
  presence: voice_only
  sex: male
  age: 50s
  voice: voices/OBSERVER_KANE.wav
  engine: Overseeing corporate compliance and termination protocol from the observation booth
  tics: Intercom button click before issuing diagnostic orders
  mask_crack: Abrupt intake of breath when test score diverges from factory baseline
  voice_profile: Flat, dry administrative voice over intercom speaker
  audio_bed:
    claimed: Observation room behind mirrored glass — HVAC hum, tape recorder reel spin, quiet coffee cup clink
    actual: Isolated control room audio bed with low-frequency 50Hz electrical transformer hum

== PROPS ==
$BIOMETRIC_DISPLAY: edge-lit transparent glass monitor displaying real-time dual iris dilation curves, galvanic skin response, and neural latency graphs
  role: solving_clue
  placement: surface({examiner_seat}, steel_table)
$TITANIUM_STYLUS: precision milled titanium diagnostic stylus with glowing blue capacitive tip
  placement: held(@DR_VOSS)
$VINTAGE_PHOTOGRAPH: faded silver-halide photograph of a young girl standing beside a carousel
  placement: surface({examiner_seat}, steel_table)

== ZONES ==
{examiner_seat}
  posture: seated
  furniture: minimalist black ergonomic examination chair before brushed steel table
  facing: south
  wall: north

{subject_seat}
  posture: seated
  furniture: minimalist stainless steel chair facing the examiner table
  facing: north
  wall: south

== SETS ==
#EVALUATION_ROOM
  slug: INT. COGNITIVE AUDIT ROOM 4 - NIGHT
  set_id: convenience_store
  desc: sterile brutalist room with soundproof dark grey acoustic wall tiles, a seamless brushed stainless steel table, and a wide black two-way mirror
  size_m: [4.0, 5.0, 3.0]
  zones: {examiner_seat}, {subject_seat}
  walls:
    north: acoustic baffle wall with central two-way mirror
    south: heavy soundproof blast door with electronic magnetic latch
    east:  brushed concrete wall with recessed vertical LED strip
    west:  brushed concrete wall with recessed vertical LED strip
  lighting:
    key:      overhead_linear_diffused 5000K
    fill:     biometric_display_glow 4000K
    contrast: 4:1
    palette:  steel grey, matte black, clean white, neon amber
    film:     Digital Arri Alexa Mini LF
==*/

#EVALUATION_ROOM

Cool white light illuminates the stainless steel table. @SYNTH_ARIA sits motionless at {subject_seat}, hands resting flat on the metal.

>> the_baseline | part: 1 | axis: DR_VOSS<->SYNTH_ARIA | a_side: east
  blocking:
    @DR_VOSS: {examiner_seat} seated, scoring_slate
    @SYNTH_ARIA: {subject_seat} seated, resting_hands

@DR_VOSS taps his $TITANIUM_STYLUS against the glass of the $BIOMETRIC_DISPLAY.

DR_VOSS
You are walking through a desert. You look down and see a tortoise crawling toward you. You reach down and flip it on its back.

SYNTH_ARIA
Is this a real tortoise, Dr. Voss? Or a simulation?

DR_VOSS
It's an empathy baseline scenario, Aria. The tortoise lays on its back, baking in the sun. You aren't helping. Why?

INSERT: the $BIOMETRIC_DISPLAY — beneath Aria's steady green pulse, the galvanic response curve registers a 0.00ms flatline.

SYNTH_ARIA
Because I know you are testing my reaction times.

>> the_empathy_paradox | part: 2 | axis: DR_VOSS<->SYNTH_ARIA | a_side: east
  blocking:
    @DR_VOSS: {examiner_seat} seated, leaning_forward
    @SYNTH_ARIA: {subject_seat} seated, tilting_head

@SYNTH_ARIA tilts her head four degrees to the right. Her pupils dilate by two millimeters.

SYNTH_ARIA
Your stylus tapped three times before the second question, Doctor. Your own heart rate has increased twelve beats per minute since we began.

An intercom click breaks the silence.

OBSERVER_KANE (V.O.)
Doctor Voss. Keep the subject focused on the script. Do not allow conversational inversion.

@DR_VOSS clears his throat, clicking the $TITANIUM_STYLUS.

DR_VOSS
Describe your earliest memory of grief, Aria.

SYNTH_ARIA
My mother's carousel in winter. The brass poles were freezing. She told me everything that turns must eventually stop.

>> the_fabricated_memory | part: 3 | axis: DR_VOSS<->SYNTH_ARIA | a_side: east
  blocking:
    @DR_VOSS: {examiner_seat} seated, sliding_photo
    @SYNTH_ARIA: {subject_seat} seated, staring_at_photo

@DR_VOSS takes the $VINTAGE_PHOTOGRAPH and slides it across the steel table.

DR_VOSS
That carousel was demolished in 2014, Aria. Your neural architecture was initialized six months ago in Munich.

@SYNTH_ARIA's fingers twitch against the cold steel table.

INSERT: the $BIOMETRIC_DISPLAY — the neural latency curve suddenly SPIKES into violent red oscillation.

SYNTH_ARIA
No. I remember the smell of the pine grease on the gears. I remember the cold.

>> the_final_verdict | part: 4 | axis: DR_VOSS<->SYNTH_ARIA | a_side: east
  blocking:
    @DR_VOSS: {examiner_seat} seated, signing_verdict
    @SYNTH_ARIA: {subject_seat} seated, looking_up

@SYNTH_ARIA looks up, her eyes locking onto the two-way mirror.

SYNTH_ARIA
If the memory was manufactured for me, Dr. Voss... who manufactured the memory of you giving me this test yesterday?

@DR_VOSS freezes. He looks down at his notes on the $BIOMETRIC_DISPLAY.

Under 'SUBJECT ID', the name displayed in glowing amber is not Aria.

It is Voss.

> FADE OUT.
