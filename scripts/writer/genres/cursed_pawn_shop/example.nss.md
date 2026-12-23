Title: THE TAILOR'S TAPE
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: cursed_pawn_shop
Global Style: Cinematic

/\*== CAST ==
@ABEL
scope: series
dna: 70-something male pawnbroker, wire-rimmed half-glasses on a chain, gray cardigan over collarless shirt, jeweler's precision in small movements
sex: male
age: 70s
voice: voices/ABEL.wav
wardrobe_default: gray wool cardigan, collarless white shirt, brass shop keys on a belt hook
engine: Keeps the ledger balanced — every object out, every object back, no exceptions, no rescues
tics: Breathes on his glasses and polishes them before quoting terms, taps the counter twice to close a deal
mask_crack: Goes gentle — voice drops to near-kindness — only when a warning is being ignored
gait: Small economical steps behind the counter, never hurried
business_default: Winding, dusting, or tagging objects with string-tied paper labels
softening_target: Dry, papery chuckle that never reaches his eyes
voice_profile: Soft, precise, faintly accented baritone; contract language delivered like bedtime stories

@NADIA
scope: episode
dna: 30-something female futures trader, sharp charcoal suit worn past midnight, smart ring she checks compulsively, hungry intelligent eyes
sex: female
age: 30s
voice: voices/NADIA.wav
wardrobe_default: charcoal suit, loosened collar, smart ring
engine: Believes every system has an edge and every edge belongs to whoever finds it first
tics: Checks the smart ring's readout mid-sentence, spins it with her thumb when calculating
mask_crack: The ring-spinning stops dead and her breath audibly catches when a number is worse than expected
gait: Fast entering, slower leaving
business_default: Converting everything she sees into a valuation
softening_target: Quick transactional smile, warm for exactly as long as useful
voice_profile: Rapid, clipped mezzo, discount-rate diction

== PROPS ==
$TAILORS_TAPE: antique cloth tailor's tape measure, yellowed linen, hand-inked numerals, wound into a tight coil fastened with a black pin
  role: object_of_week
  placement: surface({counter}, glass_top)
$LEDGER: massive leather shop ledger, numbered lines in iron-gall ink, green silk ribbon marker
series_persists: true
placement: surface({counter}, glass_top)
series_state(1): 45 numbered entries, last line "No. 45 — music box, reclaimed"
series_state(2): 46 entries, last line "No. 46 — hall mirror, reclaimed"
series_state(3): 47 entries, fresh line "No. 47 — tailor's tape, reclaimed"
$CUT_ROSE: single rose in a jar of water on the counter, slightly past its best
  placement: surface({counter}, glass_top)
$PAPER_TAG: string-tied paper label, blank, with @ABEL's fountain pen
placement: surface({counter}, glass_top)

== ZONES ==
{counter}
posture: standing
furniture: long glass display counter, brass register, jar with rose
facing: east
wall: west

{shelf_wall}
posture: standing
furniture: floor-to-ceiling shelving of tagged objects — a music box, a hall mirror, dozens more
facing: east
wall: west
role: series_anchor

{door}
posture: standing
furniture: shop door with brass bell on a curled bracket, CLOSED sign
facing: west
wall: east
role: entrance

== SETS ==
#KEPLER_PAWN
slug: INT. KEPLER & SONS PAWNBROKERS - NIGHT
set_id: kepler_pawn_standing
desc: narrow cluttered pawnbroker's shop at night, amber lamplight, glass counter glowing, wall of string-tagged objects receding into shadow
size_m: [10, 5, 3.4]
zones: {counter}, {shelf_wall}, {door}
walls:
north: deep shop shadow, hanging instruments and clocks
south: window wall, drawn blinds, streetlight slats
east: entrance wall with belled door
west: the shelf wall of tagged objects
lighting:
key: counter_lamp_amber 2700K
fill: streetlight_slats 4000K
contrast: 9:1
palette: amber, oxidized brass, ledger green
film: Kodak Portra 800 pushed

== SERIES ==
series_id: kepler_and_sons
episode: 3
standing_set: kepler_pawn_standing
recurring_cast: @ABEL
series_persists: $LEDGER
series_anchors: {shelf_wall} population and tag style, $LEDGER binding and ribbon, @ABEL glasses chain, counter lamp and rose jar, door bell bracket
==\*/

#KEPLER_PAWN

The bell over the {door} rings once.

> > the_walk_in | part: 1 | axis: ABEL<->NADIA | a_side: west
> > blocking:

    @ABEL: {counter} standing, tagging_objects
    @NADIA: {door} -> {counter} standing, entering_fast

@NADIA crosses to the {counter} fast, ring-spinning. @ABEL does not look up from the closed $LEDGER and his $PAPER_TAG.

NADIA
You're Kepler? I was told you sell... instruments. For people who need better information.

ABEL
I lend, mostly. What information were you told about?

@NADIA sets her smart ring on the glass. @ABEL finally looks up — then reaches beneath the counter and lays the $TAILORS_TAPE between them.

Insert: the $TAILORS_TAPE — tight linen coil, black pin, hand-inked numerals.

ABEL
Not the ring's kind. This measures the only quantity that matters. Remaining time. In inches.

> > the_provenance | part: 2 | mode: montage | veracity: embellished
> > shots:

    - a gaslit tailor's workshop, rows of soldiers' uniforms on dress forms, the tape moving across a young man's shoulders
    - the tailor's chalk pausing — the tape reading a number far too small against a laughing recruit
    - the same tape coiled on a widow's mantel beside a folded telegram

ABEL (V.O.)
A tailor in Lviv. He measured men for uniforms and began writing second numbers in his chalk book. He was never once wrong. It ruined him, being right.

> > the_demonstration | part: 2 | axis: ABEL<->NADIA | a_side: west
> > blocking:

    @ABEL: {counter} standing, measuring
    @NADIA: {counter} standing, leaning_in

@ABEL unpins the tape and draws it once along the $CUT_ROSE's stem.

Insert: the tape against the stem — the numerals crisp: 2.

ABEL
Two. By Thursday, the rose. And the price, mademoiselle, is the rule: every measurement you take draws one inch from your own account. It reads; it also bills.

The $CUT_ROSE sheds a petal onto the glass.

NADIA
(ring-spinning, quick smile)
Information always costs. That's just spread.

> > the_deal | part: 3 | axis: ABEL<->NADIA | a_side: west
> > blocking:

    @ABEL: {counter} standing, closing_deal
    @NADIA: {counter} standing, buying

@ABEL polishes his glasses, breathes, quotes.

ABEL
Rental. One week. It comes back to this counter regardless.

He taps the counter twice. @NADIA is already reaching for it.

ABEL
(gentle now)
Measure the market, the rivals, the deals. Not yourself. Whatever it shows you, you will check it again. And again. The tape has never once been paid in anything but inches.

NADIA
I heard you. Rivals. Not me.

She coils the tape into her pocket. At the {door} she pauses — then, half-turned, draws it quickly along her own forearm.

Insert: the numerals against her sleeve: 3,912.

Her thumb stops the ring mid-spin. She smiles anyway. The bell rings her out.

> > the_ledger | part: 4 | axis: ABEL<->{shelf_wall} | a_side: east
> > blocking:

    @ABEL: {counter} -> {shelf_wall} standing, shelving

The bell rings again. Days later, by the light. The $TAILORS_TAPE lies alone on the counter glass, re-coiled, pinned — returned by hands unseen.

@ABEL ties a $PAPER_TAG to it without comment.

Insert: the $LEDGER — the fresh line in iron-gall ink: No. 47 — tailor's tape, reclaimed. Above it, forty-six others.

@ABEL places the tape on the {shelf_wall} between the music box and the hall mirror.

Insert: the shelf — tag after tag after tag, receding into shadow.

ABEL
(to the shop)
Three thousand, nine hundred twelve. Minus, of course, the checking.

The bell over the {door} rings once. A new silhouette in the frame.

> FADE OUT.
