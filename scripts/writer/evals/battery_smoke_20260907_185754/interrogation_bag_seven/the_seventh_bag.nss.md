Title: THE SEVENTH BAG
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: interrogation
Global Style: Cinematic

/*== CAST ==
@DETECTIVE_VANCE
dna: Grizzled, sharp-eyed homicide detective with salt-and-pepper cropped hair, weathered jawline, stoic posture, deep crow's feet around calculating hazel eyes, wearing a rumpled charcoal suit and loosened necktie.
presence: on_camera
sex: male
age: 50s
voice: voices/DETECTIVE_VANCE.wav
wardrobe_default: Charcoal two-piece suit with worn cuffs, wrinkled white dress shirt, loosened dark slate tie.
engine: Absolute predatory patience; breaking arrogance by letting the suspect trap himself inside his own paranoia.
tics: Slow rhythmic tapping of fountain pen against manila folder; Deliberate unblinking eye contact during long silences
mask_crack: A razor-thin, cold half-smirk when the suspect takes the bait.
gait: Heavy, grounded, deliberate predator pace; moves in slow straight lines, dominating the Z-axis.
business_default: Arranging evidence bags in a geometric straight line along the steel table with mechanical precision
softening_target: A tired, gravelly sigh that masquerades as institutional exhaustion to disarm the suspect.
voice_profile: Low baritone, raspy, deliberate, slow conversational rhythm with surgical pauses.

@ARTHUR_KAHN
dna: Impeccably groomed executive biochemist with slicked dark hair, hollow high cheekbones, manicured hands, sharp aquiline nose, rigid upright posture, wearing a bespoke navy wool jacket with open collar.
presence: on_camera
sex: male
age: 40s
voice: voices/ARTHUR_KAHN.wav
wardrobe_default: Tailored midnight-navy wool blazer, crisp sky-blue dress shirt, gold signet ring on left pinky.
engine: Desperation to assert intellectual superiority and maintain total clinical control over the room.
tics: Subtle twitch of the left jaw masseter muscle; Obsessive smoothing of blazer cuff fabric against wrists; Rapid shallow throat-clearing before answering difficult questions
mask_crack: Hyperventilation disguised as a dry cough, trembling right index finger pressed flat against the cold steel table.
gait: Stiff, defensive, seated forward-lean with shoulders pinned back to project authority.
business_default: Interlocking manicured fingers flat on the steel table, flexing knuckle joints silently.
softening_target: Need to be acknowledged as the smartest person in the room; vanity regarding his forensic precautions.
voice_profile: Crisp, mid-Atlantic diction, clipped cadence, slightly elevated pitch when pressed on specifics.

== PROPS ==
$EVIDENCE_BAG_SEVEN: Heavy-gauge transparent evidence bag sealed with tamper-evident red tape, labeled 'ITEM #7 - SECURED RECOVERY', sitting completely empty at the table edge.
  placement: surface({detective_seat_zone}, right_elbow)
  role: solving_clue
  clue: true

$EVIDENCE_BAG_ONE: Heat-sealed plastic evidence bag containing Dr. Rostova's cracked RFID security badge.
  placement: surface({detective_seat_zone}, desk_stack)

$EVIDENCE_BAG_TWO: Sealed evidence bag holding dark navy cashmere fibers collected from the steel vault grate.
  placement: surface({detective_seat_zone}, desk_stack)

$EVIDENCE_BAG_THREE: Sealed evidence bag with chemical-resistant glass fragments displaying fluorosulfuric etching.
  placement: surface({detective_seat_zone}, desk_stack)

$EVIDENCE_BAG_FOUR: Sealed evidence bag containing a thermal toll-plaza receipt timestamped 12:08 AM.
  placement: surface({detective_seat_zone}, desk_stack)

$EVIDENCE_BAG_FIVE: Sealed evidence bag containing a luxury titanium wristwatch with cracked sapphire crystal.
  placement: surface({detective_seat_zone}, desk_stack)

$EVIDENCE_BAG_SIX: Sealed evidence bag holding a torn purple nitrile glove with fluorescent reagent powder traces.
  placement: surface({detective_seat_zone}, desk_stack)

$CASE_FILE_FOLDER: Thick buff manila case file stamped 'HOMICIDE - RESTRICTED' with metal prongs.
  placement: surface({detective_seat_zone}, center)

$NOTEPAD: Standard lined police legal pad with printed incident case headers.
  placement: surface({detective_seat_zone}, left)

$STEEL_PEN: Heavy silver ballpoint pen with retractable metal clicker.
  placement: held(@DETECTIVE_VANCE)

$WATER_GLASS: Standard thick-rimmed institutional water glass half-filled with tap water.
  placement: surface({suspect_seat_zone}, front_right)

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
desc: A cramped, windowless 3.0m x 3.5m interrogation cell with peeling gray acoustic wall tiles, a bolted rectangular stainless steel table at center, two metal chairs on opposite sides, and a massive floor-to-ceiling one-way mirror dominating the north wall beneath buzzing fluorescent tubes.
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

==*/

#POLICE_INTERROGATION_ROOM

Humming fluorescent tubes cast a harsh, bleached glare over the windowless room. The one-way mirror reflects two men positioned along the Z-axis of the cold stainless steel table.

>> baseline_perimeter | part: 1 | axis: DETECTIVE_VANCE<->ARTHUR_KAHN | a_side: east
  blocking:
    @DETECTIVE_VANCE: {door_zone} -> {detective_seat_zone} seated, taking_seat
    @ARTHUR_KAHN: {suspect_seat_zone} seated, interlocking_fingers

@DETECTIVE_VANCE steps in from the {door_zone} and takes his place at the {detective_seat_zone}, placing the $CASE_FILE_FOLDER flat on the steel. Across the table, @ARTHUR_KAHN remains motionless at the {suspect_seat_zone}, fingers interlaced with clinical precision.

@DETECTIVE_VANCE aligns $EVIDENCE_BAG_ONE and $EVIDENCE_BAG_TWO on the metal surface, then sets down $EVIDENCE_BAG_SEVEN at his right elbow, leaving its heavy red seal facing Kahn.

DETECTIVE_VANCE
Dr. Elena Rostova was murdered inside the sub-level vault at eleven-forty-two last night. You claim you were working on Floor Two until one-thirty in the morning.

ARTHUR_KAHN
Uninterrupted synthesis work in my private annex. I took the northern expressway home at quarter to two. Check the hallway keycards.

>> dismiss_first_wave | part: 1 | axis: DETECTIVE_VANCE<->ARTHUR_KAHN | a_side: east
  blocking:
    @DETECTIVE_VANCE: {detective_seat_zone} seated, tapping_pen
    @ARTHUR_KAHN: {suspect_seat_zone} seated, smirking

@DETECTIVE_VANCE taps his $STEEL_PEN rhythmically against the $CASE_FILE_FOLDER, his gaze steady and unblinking.

DETECTIVE_VANCE
We found Elena's cracked badge in the vault. And navy cashmere fibers matching your blazer caught on the exhaust grate.

ARTHUR_KAHN
Elena and I shared a hallway for five years. Fiber transfer and a cracked badge prove proximity, Detective, not homicide.

CLOSE ON: $EVIDENCE_BAG_SEVEN sitting beside Vance's elbow, thick tamper-evident red tape catching the fluorescent hum.

Kahn's lips hold a tight smirk, but his pupils dart sharply toward the untouched seventh bag.

>> rise_and_advance | part: 2 | axis: DETECTIVE_VANCE<->ARTHUR_KAHN | a_side: east
  blocking:
    @DETECTIVE_VANCE: {detective_seat_zone} -> {standing_over_table_zone} standing, towering
    @ARTHUR_KAHN: {suspect_seat_zone} seated, reaching_glass

@DETECTIVE_VANCE pushes his chair back and rises to the {standing_over_table_zone}, towering directly in Kahn's vertical frame.

He slides $EVIDENCE_BAG_THREE, $EVIDENCE_BAG_FOUR, and $EVIDENCE_BAG_FIVE forward along the steel table.

DETECTIVE_VANCE
Item Three: fluorosulfuric etched glass. Item Four: a harbor toll receipt timestamped twelve-oh-eight AM, fourteen miles away at seventy-four miles an hour. Item Five: a cracked titanium wristwatch.

@ARTHUR_KAHN reaches down, lifts the $WATER_GLASS from the {suspect_seat_zone}, and takes a measured sip.

ARTHUR_KAHN
My lab driver runs sample batches through the harbor at midnight. And my spare watch was in the common locker. That toll proves nothing.

>> mirror_orbit | part: 2 | axis: DETECTIVE_VANCE<->ARTHUR_KAHN | a_side: east
  blocking:
    @DETECTIVE_VANCE: {standing_over_table_zone} -> {back_corner_zone} standing, observing
    @ARTHUR_KAHN: {suspect_seat_zone} seated, trembling

@DETECTIVE_VANCE steps back toward the {back_corner_zone}, hands in his pockets, letting the silence stretch against the mirror.

DETECTIVE_VANCE
You told me on the record you didn't leave your annex desk until one-thirty.

INSERT SHOT: $WATER_GLASS trembling in Kahn's manicured grip, water rippling against the rim.

ARTHUR_KAHN
I misspoke about the driver's logistics! If your circumstantial junk could hold an indictment, you would have unsealed that final bag. Why haven't you touched Item Seven?

>> drop_the_trap | part: 3 | axis: DETECTIVE_VANCE<->ARTHUR_KAHN | a_side: east
  blocking:
    @DETECTIVE_VANCE: {back_corner_zone} -> {standing_over_table_zone} standing, confronting
    @ARTHUR_KAHN: {suspect_seat_zone} seated, defensive_lean

@DETECTIVE_VANCE strides from the {back_corner_zone} back to the {standing_over_table_zone}, slamming $EVIDENCE_BAG_SIX onto the steel between them.

He places $NOTEPAD beside his $STEEL_PEN, keeping his open palm hovering an inch above $EVIDENCE_BAG_SEVEN.

DETECTIVE_VANCE
Item Six. A torn purple nitrile glove recovered from the vault lockbox. The luminescent residue on the fingertips is an isotopic reagent synthesized exclusively by Elena in her vault at eleven PM. It exists nowhere else on Earth.

ARTHUR_KAHN
Cross-contamination! I assisted Elena's titration protocol earlier in the week!

DETECTIVE_VANCE
She synthesized that private batch forty minutes before she died. You were inside the vault, Arthur. And that brings us to Item Seven.

>> panic_lunge | part: 3 | axis: DETECTIVE_VANCE<->ARTHUR_KAHN | a_side: east
  blocking:
    @DETECTIVE_VANCE: {standing_over_table_zone} standing, reaching_prop
    @ARTHUR_KAHN: {suspect_seat_zone} seated, lunging_forward

Vance's fingers grip the red corner seal of $EVIDENCE_BAG_SEVEN, preparing to tear it open.

@ARTHUR_KAHN lunges forward in his seat, slamming his palms flat against the steel.

ARTHUR_KAHN
Don't break that seal! I want a proffer agreement! Second-degree murder, full cooperation, and I give you the encryption key to Elena's bio-drive right now!

>> take_confession | part: 4 | axis: DETECTIVE_VANCE<->ARTHUR_KAHN | a_side: east
  blocking:
    @DETECTIVE_VANCE: {standing_over_table_zone} -> {detective_seat_zone} seated, writing
    @ARTHUR_KAHN: {suspect_seat_zone} seated, signing

@DETECTIVE_VANCE returns to his seat at the {detective_seat_zone}. With calm efficiency, he writes the proffer terms on the $NOTEPAD using his $STEEL_PEN, then slides both across the table.

@ARTHUR_KAHN takes the $STEEL_PEN and scribbles his signature on the $NOTEPAD with shaking fingers.

ARTHUR_KAHN
The drive is in locker forty-two at the harbor marina. Elena fought back when I pulled the drive... it was an accident. Now file that seventh bag into evidence.

>> void_reveal | part: 4 | axis: DETECTIVE_VANCE<->ARTHUR_KAHN | a_side: east
  blocking:
    @DETECTIVE_VANCE: {detective_seat_zone} seated, inverting_bag
    @ARTHUR_KAHN: {suspect_seat_zone} seated, paralyzed

@DETECTIVE_VANCE pulls the $NOTEPAD back, clicks the $STEEL_PEN, and picks up $EVIDENCE_BAG_SEVEN.

With a swift yank, Vance tears off the red tamper seal, flips $EVIDENCE_BAG_SEVEN upside down, and shakes it over the empty steel table.

INSERT SHOT: $EVIDENCE_BAG_SEVEN collapsing completely flat on the metal surface—containing nothing but empty air.

DETECTIVE_VANCE
We only recovered six items from the vault, Arthur. Bag Seven was empty.

@ARTHUR_KAHN stares in paralyzed shock at the hollow plastic sheet, his mouth hanging open in silent ruin.

FADE OUT.
