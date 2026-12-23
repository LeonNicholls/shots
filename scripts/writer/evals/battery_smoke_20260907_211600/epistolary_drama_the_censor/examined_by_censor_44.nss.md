Title: EXAMINED BY CENSOR 44
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: epistolary_drama
Global Style: Cinematic

/*== CAST ==
@CLARA
dna: Pale, determined Englishwoman with ink-stained fingertips, dark hair loosely pinned back with tortoiseshell combs, tired dark circles under analytical eyes, sitting upright with rigid, defensive posture.
presence: voiceover
sex: female
age: 20s
voice: voices/clara_warm_sussex.wav
wardrobe_default: Muted dove-grey wool day dress with black lace cuffs pinned back to avoid wet ink, charcoal knit shawl.
engine: Fierce determination to decode her husband's survival through forensic analysis of censored letters.
tics: Tapping brass pen nib against thumbnail while reading; Tracing index finger over black censor bars to feel ink indentation
mask_crack: Sudden, silent hitch in breath when measuring the geometric alignment of an ink bar.
gait: Tense, contained, sitting rigidly upright at her cottage writing table.
business_default: Dipping steel nib into sepia ink pot and ruling neat margins on writing paper
softening_target: A dried sprig of lavender pressed inside the fold of Julian's first letter.
voice_profile: Intimate, warm Sussex cadence laced with quiet urgency and breathless analytical focus.

@JULIAN
dna: Gaunt, hollow-cheeked young infantry lieutenant with mud-caked temples, bloodshot eyes, stubbled jaw, and trembling dirt-stained hands clutching field stationery.
presence: voiceover
sex: male
age: 20s
voice: voices/julian_trench_exhausted.wav
wardrobe_default: Weathered British Army khaki officer's tunic, dulled brass buttons, woolen fingerless gloves.
engine: Struggle to convey emotional warmth and domestic longing across the censorship barrier before going over the top.
tics: Pausing mid-phrase with ragged, shallow breaths; Rubbing thumb across paper watermark to steady tremor
mask_crack: Abrupt voice drop when mentioning the sound of rain on canvas.
gait: Slumped trench posture, writing hunched over knees in a dugout.
business_default: Scribbling on flimsy YMCA paper with a dull lead pencil.
softening_target: Memory of the sound of Sussex church bells echoing across the meadow.
voice_profile: Husky, exhausted baritone weathered by trench damp, spoken in a soft, weary cadence.

@CENSOR_44
dna: Stoic Great War veteran with silvering temples, thin wire-rimmed spectacles, sharp aquiline nose, stiff posture from shrapnel wound, and hands steady as a master engraver.
presence: voiceover
sex: male
age: 40s
voice: voices/censor_arthur_stoic.wav
wardrobe_default: Charcoal three-piece tweed suit, black sateen sleeve protectors stained with India ink, brass War Office badge.
engine: Desperate need to preserve a beacon of human warmth and hope amidst the industrial butcher's bill of the war.
tics: Testing ruler edge against thumbnail before ruling an ink bar; Blotting excess black ink in rhythmic three-beat taps
mask_crack: Involuntary tremor in right wrist when raising the brass 'PASSED CENSOR' stamp.
gait: Measured, slow institutional stride with slight left leg stiffness.
business_default: Drawing precise, velvet-black gouache bars using a steel ruler and fine sable brush.
softening_target: He has memorized every word of Clara's letters, treating her questions as personal confidences.
voice_profile: Cultivated, melancholic London baritone with quiet reverence and deep, resonant timbre.

== PROPS ==
$FIELD_LETTERS: A bundle of yellowed YMCA wartime stationery sheets covered in cursive handwriting and crossed by dense, velvet-black India ink redaction bars.
  placement: surface({reading_desk_zone}, center)

$CENSOR_RULER: A 12-inch heavy bevelled brass drafting ruler with ink-stained straight edge and fine millimeter markings.
  placement: surface({reading_desk_zone}, right)
  role: solving_clue
  clue: true

$BLACK_INK_BOTTLE: An octagonal glass inkwell filled with dense, opaque Higgins waterproof black India ink with an ink-crusted cork stopper.
  placement: surface({reading_desk_zone}, right)

$CENSOR_STAMP: A wooden-handled circular brass hand stamp bearing the engraved insignia 'PASSED BY CENSOR NO. 44 - WAR OFFICE'.
  placement: surface({reading_desk_zone}, left)

$WAR_OFFICE_TELEGRAM: An official cream post-office telegraph slip with pasted typed strips stating Lieutenant Julian Vance was killed in action on October 12.
  placement: surface({reading_desk_zone}, left)

$FOUNTAIN_PEN: A black hard-rubber Swan fountain pen with a 14k gold nib and brass clip, dipped in sepia ink.
  placement: surface({reading_desk_zone}, center)

== ZONES ==
{central_aisle_zone}
posture: standing
furniture: central aisle zone area
facing: south

{west_aisle_browsing_zone}
posture: standing
furniture: west aisle browsing zone area
facing: east

{east_aisle_browsing_zone}
posture: standing
furniture: east aisle browsing zone area
facing: west

{reading_desk_zone}
posture: seated
furniture: reading desk zone area
facing: north

{door_zone}
posture: standing
furniture: door zone area
facing: north

== SETS ==
#POSTAL_CENSOR_ARCHIVE
slug: INT. POSTAL CENSOR ARCHIVE - NIGHT
set_id: records_room
desc: A cavernous, shadow-draped London War Office archive lined with towering iron shelving, green glass banker lamps, and long mahogany sorting tables crowded with postbags, steel drafting rulers, and ebony inkwells.
size_m: [8.0, 10.0, 3.0]
zones: {reading_desk_zone}, {central_aisle_zone}, {west_aisle_browsing_zone}, {east_aisle_browsing_zone}, {door_zone}
walls:
  north: solid painted wall with metal records shelving
  south: with door
  east: solid painted wall with metal records shelving
  west: solid painted wall with metal records shelving
lighting:
  key: warm fluorescent
  fill: 4000K
  contrast: 3:1
  palette: atmospheric moody shadows
  film: Kodak Vision3 500T

== MOTIFS ==
&BLACK_BAR_GEOMETRY
dna: Dense, razor-straight velvet-black India ink rectangles ruled across cream stationery, framing rather than destroying the surviving text.

&LAVENDER_SPRIG
dna: A pressed, dried purple lavender blossom whose delicate silhouette appears between envelope folds and beside inkwells.

==*/

#POSTAL_CENSOR_ARCHIVE

Under the green glass lamps of the archive, shadows stretch down the {central_aisle_zone} toward the {door_zone}. Along the {west_aisle_browsing_zone} and {east_aisle_browsing_zone}, iron shelves groan under thousands of impounded mailbags. At the {reading_desk_zone}, a solitary sorting station sits bathed in amber light.

> CARD: SENDER: LT. JULIAN VANCE — 14 SEPTEMBER 1917 — 3RD SUSSEX REGIMENT, B.E.F.

>> opening_letters | part: 1 | mode: montage | veracity: true
  shots:
    - extreme close-up of flimsy YMCA paper $FIELD_LETTERS, trembling fingers pressing a dried &LAVENDER_SPRIG between the creases
    - macro shot of a heavy brass $CENSOR_RULER aligning over wet cursive, beside an octagonal $BLACK_INK_BOTTLE
    - razor-sharp &BLACK_BAR_GEOMETRY striking across the page in opaque black India ink, leaving margins untouched

JULIAN (V.O.)
Dearest Clara. The billets are dry tonight. We hear only church bells across the canal. Do not worry about the rumors of heavy guns. All is quiet.

> CARD: SENDER: CLARA VANCE — 28 SEPTEMBER 1917 — SUSSEX COTTAGE

>> the_measured_margin | part: 1 | mode: montage | veracity: true
  shots:
    - @CLARA's pale fingertips drawing her $FOUNTAIN_PEN across writing paper, tracing the exact millimeter width of the censor's ink
    - the brass $CENSOR_RULER glinting beside the $FIELD_LETTERS under lamplight
    - an envelope sealed with a sprig of &LAVENDER_SPRIG beside @JULIAN's earlier dispatch

CLARA (V.O.)
Julian. The harvest is late, and the orchard is bare. You never told me if the shelling reached the canal. I read between your lines.

>> the_spared_word | part: 1 | mode: montage | veracity: embellished
  shots:
    - an extreme close-up of $FIELD_LETTERS where a flawless rectangular ink bar obliterates three full sentences
    - macro shot of &BLACK_BAR_GEOMETRY slicing through paper fibers, leaving only a single untouched word: 'Listen'

JULIAN (V.O.)
The birds still sing at dusk. Listen.

> CARD: SENDER: LT. JULIAN VANCE — 15 OCTOBER 1917 — FLANDERS SECTOR

>> the_divergence | part: 2 | mode: montage | veracity: false
  shots:
    - a flooded, desolate crater field under grey drizzle, devoid of life, an overturned empty tin helmet sinking into mire
    - macro shot of $BLACK_INK_BOTTLE on a polished desk, a fine sable brush drawing &BLACK_BAR_GEOMETRY with mathematical precision
    - the brass $CENSOR_STAMP rocking onto paper with a crisp thud: 'PASSED BY CENSOR NO. 44'

JULIAN (V.O.)
The autumn rain is soft here, Clara. We sit in warm dry dugouts, drinking tea. The lads speak only of returning home for Christmas.

> CARD: SENDER: CLARA VANCE — 29 OCTOBER 1917 — SUSSEX COTTAGE

>> the_binary_grid | part: 2 | mode: montage | veracity: true
  shots:
    - @CLARA dipping her $FOUNTAIN_PEN into sepia ink, writing questions spaced to match the exact millimeter grid of the black bars
    - her fingertip brushing a crushed &LAVENDER_SPRIG beside the stack of $FIELD_LETTERS
    - close-up of her page where the black ink of previous letters forms a deliberate pattern of alternating strokes

CLARA (V.O.)
I asked about the wool blankets, Julian. You answered about tea. If you are cold, let the black ink cross my next line. If you are safe, leave the margin clean.

>> the_unanswered_void | part: 2 | mode: montage | veracity: true
  shots:
    - an empty roadside postbox in Sussex lashed by autumn wind and rain
    - days ticking past on a calendar on Clara's desk, the ink drying on the unused $FOUNTAIN_PEN
    - an envelope arriving weeks late at the cottage, damp with rain, stamped with $CENSOR_STAMP #44

CLARA (V.O.)
No reply arrived for three weeks. Only the rain beating against the glass.

> CARD: WAR OFFICE CASUALTY TELEGRAPH — 08 NOVEMBER 1917 — LONDON

>> the_casualty_slip | part: 3 | mode: montage | veracity: true
  shots:
    - a trembling hand holding the buff-colored $WAR_OFFICE_TELEGRAM, typed paper strips reading: 'KILLED IN ACTION — OCTOBER 12'
    - macro shot of the date 'OCTOBER 12, 1917' pasted in stark black teleprinter typeface
    - the $WAR_OFFICE_TELEGRAM resting beside a wilted, brittle &LAVENDER_SPRIG

CLARA (V.O.)
Killed in action at Poelcappelle at dawn on October twelfth. The War Office telegram arrived twenty-six days late.

> CARD: SENDER: LT. JULIAN VANCE — 02 NOVEMBER 1917 — LONDON POSTMARK

>> the_impossible_letter | part: 3 | mode: montage | veracity: true
  shots:
    - a fresh envelope bearing the official purple hand-stamp $CENSOR_STAMP 'NO. 44', postmarked three weeks after Julian's death
    - unfolded $FIELD_LETTERS displaying flawless &BLACK_BAR_GEOMETRY drawn with the heavy brass $CENSOR_RULER
    - side-by-side comparison of the handwriting: the original fluid slant vs. the rigid, disciplined script of November

CLARA (V.O.)
How could dead hands write of November frost? How could a trench pencil turn to London India ink?

> RECALL: the_measured_margin/1 | delta: same framing, but the hand holding the pen is not Julian in the trenches — @CENSOR_44 in charcoal tweed and black sateen sleeve protectors sits under a green banker lamp, ruling black ink across the page | veracity: true

CLARA (V.O.)
I turned the page to the signature. It was not Julian's name.

>> the_unredacted_name | part: 3 | mode: montage | veracity: true
  shots:
    - extreme close-up of the final line of $FIELD_LETTERS where the black bar ends abruptly
    - the crisp, elegant signature beneath the ink bar: 'Arthur Pendelton, Examiner 44'

CLARA (V.O.)
The man who answered me was the man reading us.

> CARD: SENDER: ARTHUR PENDELTON, EXAMINER 44 — 14 NOVEMBER 1917 — WAR OFFICE ARCHIVE

>> the_confession | part: 4 | mode: montage | veracity: true
  shots:
    - @CENSOR_44 at the sorting desk under the green lamp, lifting the heavy brass $CENSOR_RULER from the heavy bond paper
    - the empty octagonal $BLACK_INK_BOTTLE and worn $CENSOR_STAMP resting beside the stacked $FIELD_LETTERS
    - an extreme close-up of a dried &LAVENDER_SPRIG placed carefully inside the unsealed envelope flap

CENSOR_44 (V.O.)
Forgive me, Clara. Julian fell in the mud on October twelfth before your second letter ever crossed the sea. When his mailbag arrived at my desk, I read your words to a dead man.

>> the_spared_grace | part: 4 | mode: montage | veracity: true
  shots:
    - macro shot of &BLACK_BAR_GEOMETRY where every black bar was positioned to protect her hope rather than censor military secrets
    - the final postscript on the stationery page illuminated under the soft green lamp

CENSOR_44 (V.O.)
In a city drowning in casualty rolls, your letters were the only beauty left. I wrote back so you would not sit in silence. He was gone before the first letter arrived, but you kept two men alive.

> FADE OUT.
