Title: THE OBLIQUE NIB
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: noir_confession
Global Style: Cinematic

/*== CAST ==
@JULIAN_VANE
dna: Sharp-featured man in early 40s with manicured fingernails, silver-streaked slicked hair, intense hawk-like grey eyes, immaculate posture, wearing a bespoke charcoal three-piece suit without a tie, loosened collar.
presence: on_camera
sex: male
age: 40s
voice: Deep, theatrical, velvet baritone with crisp Mid-Atlantic diction and controlled cadence..wav
wardrobe_default: Tailored charcoal wool three-piece suit, unbuttoned collar, crisp white shirt with French cuffs, no cufflinks.
engine: Desperation to maintain the illusion of an artistic mastermind to disguise that he sold out as a paid patsy.
tics: Rhythmically taps right index finger against table surface; Smooths right lapel with right thumb when challenged
mask_crack: Sudden stiffening of right wrist and a sharp swallow when forced to look down at his hands.
gait: Calculated, upright, minimal body sway; weight distributed strictly on his right hip when seated.
business_default: Fingering the edge of the metal interrogation table or twirling the water glass with his right hand.
softening_target: An underlying vanity about craftsmanship and pride in being called an 'artist' rather than a con man.
voice_profile: Smug, rhythmic, calm cadence with deliberate pauses designed to mimic intellectual superiority.

@SPECIAL_AGENT_MERCER
presence: voice_only
voice: Low, gravel-tinged alto, deadpan, deliberate pacing with razor-like pauses..wav
voice_profile: Dry, methodical, devoid of theatrical inflection, clinical forensic precision.
engine: Methodical disassembly of the suspect's crafted narrative through physical evidentiary entrapment.
audio_bed:
  actual: Observation room recording tape hiss, distant paper shuffling, rhythmic pen click.
  claimed: Quiet institutional interrogation room hum with low fluorescent ballast buzz.

@LORD_ASHWORTH
dna: Frail, gaunt 78-year-old patriarch with trembling hands, deep liver spots, hollowed cheeks, silver hair, dressed in a burgundy silk dressing gown over white pajama shirt, holding pen in left hand with severe arthritic hook.
presence: flashback_only
sex: male
age: 70s
voice: Whispering, rasping breath of an ailing octogenarian..wav
wardrobe_default: Burgundy quilted silk smoking robe, white collarless linen nightshirt.
engine: Fierce final act of justice to disinherit his corrupt eldest son before his heart stops.
tics: Heavy breath after each pen stroke; Left index finger white-knuckled on pen barrel
mask_crack: Teardrop falling on parchment during final flourish.
gait: Hunched, bedbound tremor, left-hand motor coordination intact despite stroke.
business_default: Clutching the gold fountain pen in his left hand.
softening_target: Protective devotion toward his estranged granddaughter.
voice_profile: Faltering, dry, breathless.

@VICTOR_ASHWORTH
dna: Heavy-set 52-year-old man in a bespoke pinstripe double-breasted suit, oiled receding black hair, flushed florid complexion, predatory gold signet ring on right pinky.
presence: flashback_only
sex: male
age: 50s
voice: Oily, urgent, low conspiratorial rasp..wav
wardrobe_default: Bespoke navy pinstripe suit, silk tie, gold signet ring on right pinky.
engine: Greed-driven desperation to void the genuine will by purchasing a fraudulent confession.
tics: Twisting signet ring with right index finger; Checking platinum wristwatch
mask_crack: Sweat beading along hairline when sliding the cash envelope.
gait: Pacing, predatory, looming over hotel desk.
business_default: Sliding an envelope of bearer bonds across a mahogany desk.
softening_target: Terrified of debtor prison and public disgrace.
voice_profile: Aggressive, hushed, demanding.

== PROPS ==
$VINTAGE_WATERMAN_PEN: A vintage 1948 Waterman fountain pen with a gold-plated fluted barrel, black celluloid section, and a custom ground 35-degree left-oblique gold nib resting uncapped on the steel table.
  placement: surface({detective_seat_zone}, east)

$WATER_GLASS: A standard clear heavy-bottomed glass tumbler half-filled with tap water, condensation ring on the cold surface.
  placement: surface({suspect_seat_zone}, right)

$ASHWORTH_WILL_DOCUMENT: Official legal document on heavy cream cotton rag paper titled 'Last Will and Testament of Donald Ashworth', with handwritten bequest clauses and a dark ink signature at the base.
  placement: surface({suspect_seat_zone}, center)

$WRITTEN_CONFESSION_STATEMENT: Single-page typed confession statement with blank signature line at the bottom, placed inside a manila police evidentiary folder.
  placement: surface({detective_seat_zone}, center)

== ZONES ==
{suspect_seat_zone}
posture: seated
furniture: suspect seat zone area
facing: north

{detective_seat_zone}
posture: seated
furniture: detective seat zone area
facing: north

{standing_over_table_zone}
posture: standing
furniture: standing over table zone area
facing: south

{door_zone}
posture: standing
furniture: door zone area
facing: north

{back_corner_zone}
posture: standing
furniture: back corner zone area
facing: south

== SETS ==
#POLICE_INTERROGATION_ROOM
slug: INT. POLICE INTERROGATION ROOM - NIGHT
set_id: police_interrogation_room
desc: A claustrophobic 3.0m x 3.5m interrogation cell with peeling grey acoustic panels, a scratched stainless steel table bolted to the linoleum floor, two utilitarian metal chairs, and a massive one-way observation mirror dominating the north wall. Harsh overhead fluorescent light pools cold white luminescence directly over the center of the table, leaving the corners in dim shadow.
size_m: [3.0, 3.5, 2.7]
zones: {suspect_seat_zone}, {detective_seat_zone}, {standing_over_table_zone}, {door_zone}, {back_corner_zone}
walls:
  north: solid; mirror mounted on interior face
  south: solid
  east: solid, soundproofed painted concrete wall
  west: solid
lighting:
  key: cool fluorescent
  fill: 4000K
  contrast: 3:1
  palette: atmospheric moody shadows
  film: Kodak Vision3 500T

== MOTIFS ==
&GOLD_WATERMAN_PEN
dna: A vintage 1948 Waterman 52 fountain pen with 14k gold-plated barrel, fitted with a customized 35-degree left-oblique nib that shines under directional amber light.

&IRON_GALL_INK_BLOOM
dna: Deep purplish-black iron gall ink bleeding into heavy cotton rag paper fibers, revealing unidirectional right-to-left pressure spurs and feathering.

&SEALED_WILL_PARCHMENT
dna: Heavy 100% cotton cream bond paper with an embossed Ashworth family crest in crimson wax at the top margin, bearing three handwritten testamentary clauses.

==*/

#POLICE_INTERROGATION_ROOM

Cold fluorescent light pools over the scratched stainless steel table. The observation mirror on the north wall reflects a dark, solitary figure.

>> the_table | part: 1 | axis: JULIAN_VANE<->{door_zone} | a_side: north
  blocking:
    @JULIAN_VANE: {suspect_seat_zone} seated, tapping_finger

@JULIAN_VANE sits upright in his tailored suit, rhythmically tapping his right index finger on the metal table. Before him lies the $ASHWORTH_WILL_DOCUMENT.

Across the table at {detective_seat_zone}, the uncapped $VINTAGE_WATERMAN_PEN rests in the cold light.

Insert: the $VINTAGE_WATERMAN_PEN — the 14k gold-plated barrel and its distinct 35-degree angled left-oblique nib.

SPECIAL_AGENT_MERCER (V.O.)
Forty million dollars diverted to an estranged granddaughter. You're confessing to fabricating the entire will, Mr. Vane?

JULIAN_VANE
Confessing is such a pedestrian term, Agent Mercer. I am claiming authorship.

>> the_masterpiece | part: 1 | mode: montage | veracity: embellished
  shots:
    - a velvet drafting table illuminated under a solitary lamp, &GOLD_WATERMAN_PEN gliding across &SEALED_WILL_PARCHMENT
    - extreme close-up of &IRON_GALL_INK_BLOOM feathering dark and immaculate into heavy cotton fibers
    - an unseen hand in French cuffs executing Donald Ashworth's signature with flawless theatrical flourish

JULIAN_VANE (V.O.)
Seventy-two hours isolated in my studio. Vintage iron-gall ink, antique parchment, matching every tremor. A perfect synthesis of art and deceit.

>> the_vanity | part: 1 | axis: JULIAN_VANE<->{door_zone} | a_side: north
  blocking:
    @JULIAN_VANE: {suspect_seat_zone} seated, lifting_glass

@JULIAN_VANE lifts the $WATER_GLASS with his right hand, taking a calm, measured sip.

JULIAN_VANE
You don't have a criminal in this chair. You have a master.

>> the_drift | part: 2 | mode: montage | veracity: embellished
  shots:
    - &GOLD_WATERMAN_PEN gripped in an extreme, hooked left hand pushing ink across &SEALED_WILL_PARCHMENT
    - macro shot of &IRON_GALL_INK_BLOOM displaying upward right-to-left pressure spurs
    - an ailing shadow falling across bed linens as an old hand trembles over the page

JULIAN_VANE (V.O.)
Every stroke pulled left to right across the page. I calibrated the tine flexure to mirror an old man's failing grip.

SPECIAL_AGENT_MERCER (V.O.)
The forensic report shows the ink was pushed, not pulled. The pressure angle came entirely from the left quadrant.

>> the_hesitation | part: 2 | axis: JULIAN_VANE<->{back_corner_zone} | a_side: north
  blocking:
    @JULIAN_VANE: {suspect_seat_zone} seated, freezing_hand

@JULIAN_VANE's right fingers freeze against the rim of the $WATER_GLASS. He smooths his right lapel with his thumb.

JULIAN_VANE
A master adapts to his canvas, Agent. I duplicated the man's natural hand.

SPECIAL_AGENT_MERCER (V.O.)
Donald Ashworth suffered a right-side stroke three years ago. His right arm was completely paralyzed.

>> the_false_claim | part: 3 | mode: montage | veracity: false
  shots:
    - @JULIAN_VANE alone at a drafting table, relentlessly practicing the signature with &GOLD_WATERMAN_PEN
    - dozens of rejected practice sheets of &SEALED_WILL_PARCHMENT smoldering in a bronze bowl

JULIAN_VANE (V.O.)
I practiced his signature a thousand times until my muscles remembered what his forgot!

> RECALL: the_false_claim/1 | delta: same framing, no drafting table — @JULIAN_VANE stands silent in a dark bedroom doorway watching frail @LORD_ASHWORTH in burgundy silk grip &GOLD_WATERMAN_PEN in his arthritic left hand to sign &SEALED_WILL_PARCHMENT | veracity: true

SPECIAL_AGENT_MERCER (V.O.)
(quiet)
You were just the appraiser in the hallway, Julian. You watched him sign his genuine will.

>> the_trap | part: 3 | axis: JULIAN_VANE<->{standing_over_table_zone} | a_side: north
  blocking:
    @JULIAN_VANE: {suspect_seat_zone} seated, stiffening_wrist

@JULIAN_VANE's right wrist stiffens. His hawk-like eyes lock onto the one-way mirror.

SPECIAL_AGENT_MERCER (V.O.)
The will is authentic. One hundred percent left-handed strokes. Victor wired five hundred thousand dollars to your offshore account to buy a fake confession and force the estate into intestacy.

The $WRITTEN_CONFESSION_STATEMENT lies before him on the steel table.

SPECIAL_AGENT_MERCER (V.O.)
If you forged it with that pen, sign your confession.

>> the_truth | part: 4 | mode: montage | veracity: true
  shots:
    - @VICTOR_ASHWORTH in a smoke-filled hotel room, gold signet ring flashing as he shoves a cash envelope to @JULIAN_VANE
    - @LORD_ASHWORTH's frail left hand pressing a crimson wax seal onto &SEALED_WILL_PARCHMENT, a tear falling on the linen

No narration. Only the distant click of a tape recorder.

>> the_oblique_nib | part: 4 | axis: JULIAN_VANE<->{detective_seat_zone} | a_side: north
  blocking:
    @JULIAN_VANE: {suspect_seat_zone} seated, reaching_right_hand

Insert: the $VINTAGE_WATERMAN_PEN beside the $WRITTEN_CONFESSION_STATEMENT. The 35-degree left-oblique nib glints under the cold light.

@JULIAN_VANE reaches out with his dominant right hand and picks up the $VINTAGE_WATERMAN_PEN.

He presses the nib to the signature line of the $WRITTEN_CONFESSION_STATEMENT.

The right-handed angle snags against the oblique cut. The gold tines gouge deeply, tearing through the heavy paper with a sharp, violent SCRATCH.

His mask shatters. He stares in horror at his own right hand.

JULIAN_VANE
(whispering)
...He paid me half a million... to prove the will was real.

He drops the $VINTAGE_WATERMAN_PEN onto the stainless steel table. It rolls and stops.

> FADE OUT.
