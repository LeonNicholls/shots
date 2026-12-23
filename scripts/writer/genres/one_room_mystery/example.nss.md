Title: THE THERMAL SIGNATURE
Author: Screenwriter John
Draft date: 2026-07-24
Format: NoosphereScreenplay v0.2
Genre: one_room_mystery
Global Style: Cinematic

/\*== CAST ==
@JULIAN
dna: 30-something male executive, tailored dark suit, sleek platinum watch, cold condescending expression
sex: male
age: 30s
voice: voices/JULIAN.wav
wardrobe_default: tailored dark suit, white dress shirt, silk tie
engine: Desperation to maintain status through rigid superiority and condescension
tics: Adjusts platinum watch strap when pressed, holds eye contact a second too long
mask_crack: Micro-swallow and sudden jaw clench when thermal physics are mentioned
gait: Measured, predatory posture, perfectly still shoulders
business_default: Polishing platinum watch or turning titanium flask
softening_target: Patrician smile and dismissive chuckle
voice_profile: Clipped, aristocratic cadence with razor-sharp articulation

@MILLER
dna: 50-something male detective, rumpled beige trench coat, tired eyes, disarming smile
sex: male
age: 50s
voice: voices/MILLER.wav
wardrobe_default: rumpled trench coat over wrinkled shirt
engine: Disarming self-deprecation masking surgical deductive observation
tics: Scratches back of neck, fumbles with paper cup before asking lethal questions
mask_crack: Eyes sharpen into piercing steel gaze at the moment of reveal
gait: Shuffling, slightly stooped posture, deceptive lack of urgency
business_default: Sipping from disposable paper cup or patting pockets for notes
softening_target: Apologetic self-effacing chuckles ("Forgive me, just one detail...")
voice_profile: Gravelly, conversational, slightly rambling cadence

== PROPS ==
$TITANIUM_FLASK: sleek dark matte-finish vacuum-insulated titanium tumbler
  placement: surface({table}, mahogany_top)
$COFFEE_CUP: generic disposable paper coffee cup with cardboard sleeve
placement: held(@MILLER)
$CASE_FOLDERS: dog-eared manila case file folders with loose papers
  placement: surface({table}, mahogany_top)
$PLATINUM_WATCH: luxury platinum automatic chronograph wristwatch with dark alligator strap
placement: held(@JULIAN)
role: solving_clue

== ZONES ==
{table}
posture: seated
furniture: dark mahogany conference table with executive chairs
facing: east
wall: west

{glass_door}
posture: standing
furniture: sliding glass door frame
facing: east
wall: south
role: entrance

{window}
posture: standing
furniture: floor-to-ceiling rain-streaked window
facing: west
wall: east

== SETS ==
#GLASS_CONFERENCE_ROOM
slug: INT. GLASS CONFERENCE ROOM - NIGHT
set_id: office_conference
desc: sleek glass conference room at night, rain-streaked windows, dark mahogany table, cool fluorescent overhead lighting
size_m: [6, 4.5, 2.7]
zones: {table}, {glass_door}, {window}
walls:
south: floor-to-ceiling glass wall + sliding door
north: solid charcoal acoustic wall
east: floor-to-ceiling window looking onto dark rainy city
west: solid charcoal acoustic wall
lighting:
key: overhead_cool_fluorescent 5600K
fill: 4500K
contrast: 3:1
palette: charcoal gray, cool blue, mahogany brown
film: Fujifilm Superia 400
==\*/

#GLASS_CONFERENCE_ROOM

Rain streaks the floor-to-ceiling windows outside.

> > intro_tap | part: 1 | axis: JULIAN<->MILLER | a_side: east
> > blocking:

    @JULIAN: {table} seated, checking_phone

@JULIAN sits at the {table}, checking his phone impatiently. His $PLATINUM_WATCH glints under the cold ceiling lights.

> > disarming_entry | part: 1 | axis: JULIAN<->MILLER | a_side: east
> > blocking:

    @JULIAN: {table} seated, listening
    @MILLER: {glass_door} -> {table} standing, entering

The sliding {glass_door} opens. @MILLER stumbles in clutching a lukewarm $COFFEE_CUP and a messy stack of $CASE_FOLDERS.

JULIAN
(not looking up)
Detective Miller, I assume? I was told this would take five minutes.

MILLER
Right! Yes, sorry. Floor waxers in the lobby... like skating on ice.

@MILLER sets his messy $CASE_FOLDERS on the {table}. He squints at a $TITANIUM_FLASK sitting near @JULIAN.

MILLER
Say, Mr. Vance... is that one of those smart titanium vacuum flasks?

JULIAN
Yes. It's titanium. Why?

MILLER
Just curious. Mine goes cold in twenty minutes.

> > orbit_table | part: 2 | axis: JULIAN<->MILLER | a_side: north
> > blocking:

    @JULIAN: {table} seated, defensive
    @MILLER: {table} -> {window} standing, pacing

@MILLER slowly paces behind @JULIAN's chair, tapping a finger on the polished mahogany {table}.

JULIAN
I spent the entire evening on the 12th floor refactoring legacy code. My keycard never swiped into Server Room B.

MILLER
Keycards, right. But surgical gloves don't do much for heat transfer in a 62-degree room.

JULIAN
Heat? What on earth are you talking about?

> > the_turn | part: 3 | axis: JULIAN<->MILLER | a_side: east
> > blocking:

    @JULIAN: {table} seated, tense
    @MILLER: {window} -> {glass_door} standing, walking_away

@MILLER gathers his $CASE_FOLDERS, walks toward the {glass_door}, and pauses.

MILLER
Oh... just one more thing, Mr. Vance.

> > checkmate | part: 4 | axis: JULIAN<->MILLER | a_side: east
> > blocking:

    @JULIAN: {table} seated, frozen
    @MILLER: {glass_door} standing, pointing

@MILLER points his $COFFEE_CUP at @JULIAN's right forearm on the {table}.

MILLER
Your platinum watch casing conducts heat like a charm. The thermal camera captured the exact circular outline of a 42mm watch stamped into the mahogany desk at 9:14 PM.

@JULIAN stares in deafening silence.

> FADE OUT.
