Title: ASHES, MOSTLY
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: noir_confession
Global Style: Cinematic

/\*== CAST ==
@EDDIE
dna: 60-something male ex-marina owner, salt-white stubble, wind-burned face, brown corduroy blazer gone soft at the elbows, careful storyteller's hands
sex: male
age: 60s
voice: voices/EDDIE.wav
wardrobe_default: brown corduroy blazer, open-collar flannel shirt
engine: Needs his version of that night to be the one that survives him
tics: Squares the sugar packets into rows, thumbs the table edge like a coin
mask_crack: His storyteller's hands go flat and dead on the table when the true image surfaces
gait: Slow, deliberate, a man conserving something
business_default: Turning his coffee cup a quarter-turn at a time
softening_target: Warm rueful chuckle, "you'd have liked her" asides
voice_profile: Weathered baritone, unhurried, polished cadences of a story told many times

@DETECTIVE_ROWE
presence: voice_only
sex: female
age: 40s
voice: voices/ROWE.wav
engine: Lets silence do the interrogating
voice_profile: Flat, patient alto; questions phrased as observations
audio_bed:
claimed: none
actual: same diner room tone as @EDDIE — she is across the table, never shown

@VERA
presence: flashback_only
dna: 50-something female business partner, silver-streaked dark hair pinned up, crimson silk scarf, quick appraising eyes
sex: female
age: 50s
engine: Exists now only as Eddie chooses to remember her

== PROPS ==
$BRASS_LIGHTER: dented brass trench lighter engraved "V.", scratch across the initial
  role: solving_clue
  placement: surface({booth}, formica_top)
$COFFEE_CUP: white diner mug, coffee gone cold
placement: held(@EDDIE)
$SUGAR_PACKETS: scatter of paper sugar packets
placement: surface({booth}, formica_top)

== ZONES ==
{booth}
posture: seated
furniture: red vinyl diner booth, formica table
facing: north
wall: south

{counter}
posture: standing
furniture: long counter, dormant coffee machine
facing: south
wall: north

{door}
posture: standing
furniture: glass diner door, CLOSED sign facing in
facing: east
wall: east
role: entrance

== SETS ==
#NIGHT_DINER
slug: INT. HARBORSIDE DINER - NIGHT
set_id: harborside_diner
desc: closed harborside diner past midnight, one booth lit, rain-fogged windows, red vinyl and chrome, coffee machine dark
size_m: [9, 6, 3]
zones: {booth}, {counter}, {door}
walls:
north: counter wall with dark kitchen pass
south: window wall, fogged glass, harbor lights smeared beyond
east: glass door wall
west: booth row wall with framed fishing photos
lighting:
key: single_pendant_warm 2900K
fill: window_sodium_glow 2200K
contrast: 7:1
palette: oxblood red, chrome, sodium amber
film: Kodak Double-X 5222

== MOTIFS ==
&RED_SCARF
dna: crimson silk scarf, hand-rolled edges, always catching wind or light

&BLUE_FLAME
dna: low blue pilot-light flame, hissing steady, almost gentle

&BOATHOUSE_DOOR
dna: white wooden boathouse door, brass slide bolt, paint peeling in long curls
==\*/

#NIGHT_DINER

Rain fog on the windows. One booth lit like a stage.

> > the_table | part: 1 | axis: EDDIE<->{door} | a_side: east
> > blocking:

    @EDDIE: {booth} seated, squaring_sugar_packets

@EDDIE squares the $SUGAR_PACKETS into rows. Beside his cup, the $BRASS_LIGHTER sits on the formica.

Insert: the $BRASS_LIGHTER — the engraved "V.", the scratch.

DETECTIVE ROWE (V.O.)
Tell it however you like, Mr. Casale. We have all night.

EDDIE
Then I'll tell it like it was.

> > the_version | part: 1 | mode: montage | veracity: embellished
> > shots:

    - @VERA laughing on the marina dock at golden hour, &RED_SCARF lifting in the wind
    - @EDDIE's hand cupping a flame to @VERA's cigarette, the &BOATHOUSE_DOOR open behind them, sunset pouring through
    - the two of them toasting paper cups over a ledger, harbor lights soft beyond

EDDIE (V.O.)
Thirty years, that marina. Vera kept the books, I kept the boats. That last night we worked late — ledger night. She loved ledger night.

> > the_smooth_detail | part: 1 | axis: EDDIE<->{door} | a_side: east
> > blocking:

    @EDDIE: {booth} seated, turning_cup

EDDIE
I stepped out for cigarettes. Ten minutes. Ten minutes, and the whole world caught fire.

His delivery lands a little too smoothly. He turns the $COFFEE_CUP a quarter-turn.

> > the_cracks | part: 2 | mode: montage | veracity: embellished
> > shots:

    - the &BOATHOUSE_DOOR at night, and low in frame, the brass slide bolt already thrown
    - &BLUE_FLAME hissing under a copper water heater, steady, almost gentle
    - @VERA at the ledger desk, &RED_SCARF hung on the coat hook BEHIND the door

EDDIE (V.O.)
When I came back the smoke was already through the roof vents. I went for the door — she always left it open for the breeze —

DETECTIVE ROWE (V.O.)
The fire report says the door was bolted. From outside.

> > the_hesitation | part: 2 | axis: EDDIE<->{counter} | a_side: north
> > blocking:

    @EDDIE: {booth} seated, hands_stilling

@EDDIE's hands pause over the $SUGAR_PACKETS.

EDDIE
Bolts... a fire does strange things to a building, Detective.

> > the_slip | part: 3 | mode: montage | veracity: false
> > shots:

    - @EDDIE hammering on the &BOATHOUSE_DOOR, flames in the window, screaming her name
    - @EDDIE's blazer sleeve catching, him tearing it off, staggering back from the heat

EDDIE (V.O.)
I burned my arm trying. You want to see the scar? I have the scar.

> RECALL: the_slip/1 | delta: same composition, no flames yet — @EDDIE's hand calmly sliding the brass bolt shut, &BLUE_FLAME reflected small in the door's window | veracity: true

DETECTIVE ROWE (V.O.)
(quiet)
The burn unit saw you at 9:40. The heater was tampered with before nine.

> > the_flat_hands | part: 3 | axis: EDDIE<->{door} | a_side: east
> > blocking:

    @EDDIE: {booth} seated, hands_flat

@EDDIE's storyteller hands lie flat and dead on the formica.

EDDIE
...She was going to sell my marina out from under me.

> > the_truth | part: 4 | mode: montage | veracity: true
> > shots:

    - the &BOATHOUSE_DOOR bolted, &BLUE_FLAME blooming sudden and enormous behind the glass
    - the &RED_SCARF on its hook by the door, going to ash first

No narration. Only the fire's sound.

> > the_lighter | part: 4 | axis: EDDIE<->{door} | a_side: east
> > blocking:

    @EDDIE: {booth} seated, reaching

DETECTIVE ROWE (V.O.)
One thing, Mr. Casale. You told the insurance men you lost your lighter in the fire.

Insert: the $BRASS_LIGHTER on the formica. The "V.". The scratch.

@EDDIE looks at it a long moment. Then he picks it up and flicks it — one small flame in the empty diner.

EDDIE
(barely audible)
Vera gave me this.

> FADE OUT.
