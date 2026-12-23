Title: ROOM 408
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: time_loop_room
Global Style: Cinematic

/\*== CAST ==
@IRIS
dna: late-20s female traveling sound archivist, oversized cardigan over slip dress, unpinned dark hair, sharp observant eyes ringed with exhaustion
sex: female
age: late 20s
voice: voices/IRIS.wav
wardrobe_default: mustard oversized cardigan, ivory slip dress, bare feet
engine: Catalogs the world compulsively to keep panic at arm's length
tics: Counts objects under her breath, presses thumbnail into pen cap when thinking
mask_crack: The counting stops mid-number and her eyes go glassy when logic fails her
gait: Quick precise steps, freezes completely between movements like a paused recording
business_default: Straightening objects into rows, winding the clock stem, clicking the pen
softening_target: Breathy incredulous laugh at her own predicament
voice_profile: Quiet, quick mezzo that narrates to itself in fragments and lists

== PROPS ==
$BRASS_CLOCK: small brass wind-up alarm clock, hands frozen at 3:33
  placement: surface({desk}, walnut_top)
$RECORD_PLAYER: portable suitcase turntable, needle resting mid-groove on a jazz LP
placement: surface({desk}, walnut_top)
$NOTEBOOK: pocket field-recording logbook, elastic band, pen loop
  persists: true
  role: solving_clue
  placement: surface({desk}, walnut_top)
  state(1): last entry "Rm 408 — hum at 60Hz?", 3 faint tally marks in margin
  state(2): 47 tally marks crowding the margin, one fresh
  state(3): 48 tally marks; earlier page in her own hand: "THE DOOR IS THE RESET. STOP OPENING IT."
  state(4): 48 tally marks; a final line: "sit still until 3:34"
$FOUNTAIN_PEN: tortoiseshell fountain pen, cap chewed at the clip
placement: surface({desk}, walnut_top)
$MATCHBOOK: hotel matchbook, "HOTEL MERIDIAN — ROOM 408" in gold foil
placement: surface({nightstand}, glass_top)

== ZONES ==
{bed}
posture: lying
furniture: brass-frame double bed, rumpled emerald quilt
facing: west
wall: east

{desk}
posture: standing
furniture: walnut writing desk with clock, turntable, and logbook
facing: south
wall: south

{nightstand}
posture: standing
furniture: glass-top nightstand with matchbook and dead rotary phone
facing: east
wall: east

{door}
posture: standing
furniture: heavy paneled hotel door, brass chain, peephole
facing: north
wall: north
role: entrance

== SETS ==
#HOTEL_ROOM_408
slug: INT. HOTEL ROOM 408 - NIGHT
set_id: hotel_room_408
desc: faded mid-century hotel room at night, emerald and walnut tones, a red VACANCY neon outside the window blinking on a fixed rhythm, dust motes in lamp light
size_m: [5, 4, 2.8]
zones: {bed}, {desk}, {nightstand}, {door}
walls:
north: paneled wall + hotel room door
south: walnut desk wall with framed seaside print
east: window wall, red neon blink through sheer curtains
west: wardrobe wall with mirrored closet door
lighting:
key: bedside_lamp_warm 2700K
fill: neon_red_pulse 1800K
contrast: 6:1
palette: emerald green, walnut brown, neon red
film: Kodak Vision3 500T

== LOOP ==
trigger: opening the {door}
reset_state:
@IRIS: {bed} lying, waking
$BRASS_CLOCK: surface({desk}), hands at 3:33
$RECORD_PLAYER: surface({desk}), needle mid-groove, same bar of jazz
$FOUNTAIN_PEN: surface({desk}), capped
$MATCHBOOK: surface({nightstand}), unburnt
persists: $NOTEBOOK
anchors: $BRASS_CLOCK hands at 3:33, neon blink rhythm, quilt rumple pattern, needle position on LP
==\*/

#HOTEL_ROOM_408

Red neon pulses through the curtains. A $RECORD_PLAYER murmurs the same lazy bar of jazz. The $BRASS_CLOCK reads 3:33.

> > wake | part: 1 | loop: 1 | axis: IRIS<->{door} | a_side: east
> > blocking:

    @IRIS: {bed} lying, waking

@IRIS wakes mid-breath, as if resuming rather than starting. She counts the room under her breath.

IRIS
Clock. Record. Pen. Matches. Okay. Checkout.

> > first_exit | part: 1 | loop: 1 | axis: IRIS<->{door} | a_side: east
> > blocking:

    @IRIS: {bed} -> {door} standing, leaving

She crosses to the {door}, slides the chain, and pulls it open onto darkness.

> RESET.

> > wake | part: 2 | loop: 2 | axis: IRIS<->{door} | a_side: east
> > blocking:

    @IRIS: {bed} lying, waking

Same breath. Same bar of jazz. @IRIS sits up slowly. The $BRASS_CLOCK: 3:33.

IRIS
No. I was— I just did this.

> > the_inventory | part: 2 | loop: 2 | axis: IRIS<->{desk} | a_side: south
> > blocking:

    @IRIS: {bed} -> {desk} standing, testing

@IRIS moves the $MATCHBOOK to the desk, uncaps the $FOUNTAIN_PEN, drags a fresh tally in the $NOTEBOOK, and — watching the room — opens the {door}.

> RESET.

> > the_audit | part: 3 | loop: 3 | axis: IRIS<->{desk} | a_side: south
> > blocking:

    @IRIS: {bed} -> {desk} standing, auditing

The $MATCHBOOK sits back on the {nightstand}. The pen: capped. @IRIS snatches up the $NOTEBOOK.

Insert: the margin — forty-eight tally marks. Her fresh one, and forty-seven she never made.

IRIS
(counting stops mid-number)
...forty-eight?

> > the_false_exit | part: 3 | loop: 3 | axis: IRIS<->{door} | a_side: north
> > blocking:

    @IRIS: {desk} -> {door} standing, frantic

She tries everything fast — window latch, closet mirror, dead rotary phone — then wrenches the {door} open in fury.

> RESET.

> > the_message | part: 4 | loop: 4 | axis: IRIS<->{desk} | a_side: south
> > blocking:

    @IRIS: {bed} -> {desk} standing, reading

@IRIS goes straight for the $NOTEBOOK, flipping backward past the tallies.

Insert: an earlier page, her own handwriting, pressed hard: THE DOOR IS THE RESET. STOP OPENING IT. Below, smaller: sit still until 3:34.

IRIS
(breathy, incredulous laugh)
I've been telling myself. Forty-eight times.

> > the_stillness | part: 4 | loop: 4 | axis: IRIS<->$BRASS_CLOCK | a_side: south
> > blocking:

    @IRIS: {desk} -> {bed} seated, waiting

@IRIS sits on the {bed}, hands folded, eyes on the $BRASS_CLOCK. The {door} waits behind her. She doesn't turn.

The neon pulses. The record murmurs.

Insert: the $BRASS_CLOCK — the minute hand shudders... and clicks to 3:34.

The record slides into the next song. Somewhere down the hall, an elevator chimes.

@IRIS exhales, and laughs until it almost sounds like crying.

> FADE OUT.
