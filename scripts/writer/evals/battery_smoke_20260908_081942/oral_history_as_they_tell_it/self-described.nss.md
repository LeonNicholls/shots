Title: SELF-DESCRIBED
Author: Screenwriter Agent
Draft date: 2026-09-08
Format: NoosphereScreenplay v0.2
Genre: oral_history
Global Style: Cinematic

/*== CAST ==
@JULIAN_VANE
dna: Sharp predatory features, slicked-back salt-and-pepper hair, manicured stubble, hyper-intense off-lens eye contact, tailored charcoal three-piece suit without a tie.
presence: on_camera
sex: male
age: 40s
voice: voice_julian.wav
wardrobe_default: Charcoal bespoke wool suit, unbuttoned crisp white Egyptian cotton collar, platinum skeleton watch.
engine: Desperation to preserve his self-image as a visionary martyr betrayed by incompetent subordinates.
tics: Repeatedly taps platinum signet ring against tabletop; Swallows hard when pressed on wire timestamps
mask_crack: Micro-twitch at the corner of his left eye followed by sudden defensive backward recoil into the chair.
gait: Dominant forward-leaning posture, arms wide on armrests to physically claim the frame.
business_default: Rotating an unlit Churchill cigar slowly between his knuckles
softening_target: Desperate craving to be remembered as a tech pioneer rather than a bankrupt con artist.
voice_profile: Silky, rehearsed baritone with theatrical cadence and sudden sharp plosives when challenged.

@HELENA_CROSS
dna: Severe cheekbones, tightly pinned blonde chignon, guarded posture, dark circles concealed under heavy foundation, cobalt blue tailored blazer with silver lapel pin.
presence: on_camera
sex: female
age: 30s
voice: voice_helena.wav
wardrobe_default: Cobalt blue tailored blazer, cream silk blouse buttoned to collarbone, discreet silver earrings.
engine: To project the image of an exploited, hyper-loyal corporate workhorse while concealing her role as the financial architect.
tics: Constantly adjusts silver lapel pin; Rapid shallow inhalations before delivering rehearsed denials
mask_crack: Fingers freeze mid-motion on the stem of her water glass when the Cayman routing code is read aloud.
gait: Rigid upright spine, shoulders locked against the chair back, hands clenched defensively in her lap.
business_default: Dabbing lipstick traces from the rim of a crystal water glass with a linen napkin
softening_target: Exhaustion and deep bitterness at bearing the public humiliation of regulatory depositions.
voice_profile: Crisp, clipped mid-Atlantic diction, measured and icy, escalating into sharp defensiveness.

@MARCUS_THORNE
dna: Silver receding hair, tortoise-shell reading glasses perched on nose bridge, heavy jowls, rumpled tweed jacket with leather elbow patches, deceptive grandfatherly demeanor.
presence: on_camera
sex: male
age: 60s
voice: voice_marcus.wav
wardrobe_default: Brown herringbone tweed sport coat, light blue oxford shirt, gold collar bar, amber-tinted glasses.
engine: To maintain the illusion of an elder statesman above the fray while hiding behind attorney-client privilege.
tics: Polishes glasses with a microfiber cloth when evading questions; Smiles patronizingly before delivering evasive answers
mask_crack: Abrupt freeze in his polite smile, followed by looking off-camera to an unseen legal aide.
gait: Relaxed, sink-in slouch that masks hyper-vigilant observation of the interviewer.
business_default: Flipping through a leather-bound legal pad with an antique fountain pen
softening_target: Pride in his unblemished 35-year legal career, shattering under public disbarment.
voice_profile: Paternal, gravelly timbre with deliberate pauses and smooth rhetorical deflections.

@INTERVIEWER
presence: voice_only
voice: voice_interviewer.wav
voice_profile: Neutral, precise, low-resonance investigative voice delivered with flat forensic clarity.
engine: To systematically dismantle self-aggrandizing mythologies through hard documentary physical evidence.
audio_bed:
  actual: clinical broadcast studio silence
  claimed: dead room tone with directional studio mic focus

== PROPS ==
$MONTECRISTO_CIGAR: Unlit Churchill-size dark Maduro cigar with a gold paper embossed band.
  persists: true
  placement: held(@JULIAN_VANE)

$WATER_GLASS: Heavy-bottomed crystal tumbler filled with iced water and a lemon slice, sweating condensation.
  persists: true
  placement: held(@HELENA_CROSS)

$FOUNTAIN_PEN: Vintage tortoiseshell resin fountain pen with an 18k gold nib.
  persists: true
  placement: held(@MARCUS_THORNE)

$LEGAL_PAD: Yellow legal rule notepad in a brown distressed leather desk folio.
  persists: true
  placement: surface({exec_at_desk_zone}, center)

$ESCROW_RELEASE_BINDER: Black leather folio binder containing the original October 14, 2023 Escrow Release Authorization, stamped with purple ink Cayman Overseas Trust seal and bearing three distinct physical signatures.
  persists: true
  placement: surface({drinks_cabinet_zone}, center)
  role: solving_clue
  clue: true

== ZONES ==
{exec_at_desk_zone}
posture: seated
furniture: exec at desk zone area
facing: north

{visitor_chair_w_zone}
posture: seated
furniture: visitor chair w zone area
facing: east

{visitor_chair_e_zone}
posture: seated
furniture: visitor chair e zone area
facing: west

{sofa_zone}
posture: seated
furniture: sofa zone area
facing: north

{armchair_w_zone}
posture: seated
furniture: armchair w zone area
facing: east

{door_zone}
posture: standing
furniture: door zone area
facing: north

{window_zone}
posture: standing
furniture: window zone area
facing: south

{drinks_cabinet_zone}
posture: standing
furniture: drinks cabinet zone area
facing: south

== SETS ==
#EXECUTIVE_SUITE_INTERVIEW_STAGES
slug: INT. EXECUTIVE SUITE INTERVIEW STAGES - DAY
set_id: executive_office
desc: A sprawling mid-century mahogany executive penthouse suite converted into three distinct documentary interview zones with controlled cinematic key lighting and muted backdrops.
size_m: [7.0, 8.0, 3.0]
zones: {exec_at_desk_zone}, {visitor_chair_w_zone}, {visitor_chair_e_zone}, {sofa_zone}, {armchair_w_zone}, {door_zone}, {window_zone}, {drinks_cabinet_zone}
walls:
  north: solid; credenza against
  south: solid
  east: with floor-to-ceiling window AND door
  west: solid; drinks cabinet against
lighting:
  key: cool fluorescent
  fill: 4000K
  contrast: 3:1
  palette: atmospheric moody shadows
  film: Kodak Vision3 500T

== GRAPHICS ==
^TITLE_CARD
kind: bug
position: top_left
style: Documentary Title Banner / Format Disclaimer: "ALL INTERVIEWEE TITLES SELF-DESCRIBED"

^CHYRON_JULIAN_SELF
kind: lower_third
position: lower_third
style: White Helvetica Bold: "JULIAN VANE — Founder & Visionary Entrepreneur"

^CHYRON_HELENA_SELF
kind: lower_third
position: lower_third
style: White Helvetica Bold: "HELENA CROSS — The Only One Who Stayed Loyal"

^CHYRON_MARCUS_SELF
kind: lower_third
position: lower_third
style: White Helvetica Bold: "MARCUS THORNE — General Counsel (Retired, Happily)"

^CHYRON_JULIAN_VERIFIED
kind: lower_third
position: lower_third
style: Red Accent on Slate: "JULIAN VANE — Undischarged Bankrupt (SEC Barred, Case #23-8819)"

^CHYRON_HELENA_VERIFIED
kind: lower_third
position: lower_third
style: Red Accent on Slate: "HELENA CROSS — Lead Plaintiff, Cross v. Vane ($0 Recovery Settlement, 2019-2024)"

^CHYRON_MARCUS_VERIFIED
kind: lower_third
position: lower_third
style: Red Accent on Slate: "MARCUS THORNE — Disbarred & Injunction Bound (Sanction #409-B)"

== MOTIFS ==
&PURPLE_ESCROW_STAMP
dna: Bold ultraviolet-ink circular bank endorsement stamp reading 'FUNDS CLEARED - CAYMAN OVERSEAS TRUST - 11:42 PM'

&SHREDDER_RIBBONS
dna: Fine vertical ribbons of 24lb watermarked executive letterhead spilling from an industrial cross-cut shredder bin

==*/

#EXECUTIVE_SUITE_INTERVIEW_STAGES

>> p1_disclaimer | part: 1 | axis: JULIAN_VANE<->INTERVIEWER | a_side: east
  blocking:
    @JULIAN_VANE: {armchair_w_zone} seated, addressing_interviewer

^TITLE_CARD
^CHYRON_JULIAN_SELF
@JULIAN_VANE leans forward in {armchair_w_zone}, claiming the wide armrests with both elbows, the panoramic {window_zone} catching morning grey behind him. He slowly rotates an unlit $MONTECRISTO_CIGAR across his knuckles.

JULIAN_VANE
AuraCore was a four-hundred-million-dollar biotech pioneer. On October fourteenth, 2023, somebody liquidated the entire operating treasury in eleven minutes.

>> p1_helena_intro | part: 1 | axis: HELENA_CROSS<->INTERVIEWER | a_side: west
  blocking:
    @HELENA_CROSS: {visitor_chair_w_zone} seated, addressing_interviewer

^CHYRON_HELENA_SELF
@HELENA_CROSS sits rigid in {visitor_chair_w_zone}, opposite the empty {visitor_chair_e_zone}. Her fingers grip the cold, sweating crystal $WATER_GLASS resting in her lap, ice clinking softly.

HELENA_CROSS
Fourteen point two million dollars. By eight the next morning, one hundred eighty research scientists were locked out at the lobby turnstiles.

>> p1_marcus_intro | part: 1 | axis: MARCUS_THORNE<->INTERVIEWER | a_side: north
  blocking:
    @MARCUS_THORNE: {exec_at_desk_zone} seated, addressing_interviewer

^CHYRON_MARCUS_SELF
@MARCUS_THORNE slouches comfortably at {exec_at_desk_zone}, near the leather {sofa_zone}. He taps the gold nib of his $FOUNTAIN_PEN against the leather-bound $LEGAL_PAD on the desk.

MARCUS_THORNE
A catastrophic regulatory collapse. I was already on the commuter train out to my Vermont home by six that evening. I had no idea until morning.

>> p1_broll_shared | part: 1 | mode: montage | veracity: embellished
shots:
  - the dark executive penthouse at midnight, moonlight spilling through {window_zone}
  - industrial bins overflowing with cascading &SHREDDER_RIBBONS beneath the desk
  - the black $ESCROW_RELEASE_BINDER resting closed on the mahogany surface of {drinks_cabinet_zone}, stamped with the faint outer ring of &PURPLE_ESCROW_STAMP
  - the heavy double doors at {door_zone} swinging shut under red emergency exit lights

A silent montage of corporate desolation. On the sideboard, the black binder sits unremarked.

>> p1_julian_alibi | part: 1 | axis: JULIAN_VANE<->INTERVIEWER | a_side: east
  blocking:
    @JULIAN_VANE: {armchair_w_zone} seated, addressing_interviewer

JULIAN_VANE
I was hosting venture partners at the Four Seasons in Midtown from nine-thirty until midnight. My server credentials were revoked while I was ordering dessert.

>> p1_turn | part: 1 | axis: HELENA_CROSS<->INTERVIEWER | a_side: west
  blocking:
    @HELENA_CROSS: {visitor_chair_w_zone} seated, addressing_interviewer

@HELENA_CROSS dabs a drop of condensation from the rim of the $WATER_GLASS in her lap with a linen napkin, smirking cold and sharp.

HELENA_CROSS
Julian didn't get locked out at dinner. He ordered the purge from his private suite.

>> p2_julian_blame | part: 2 | axis: JULIAN_VANE<->INTERVIEWER | a_side: east
  blocking:
    @JULIAN_VANE: {armchair_w_zone} seated, addressing_interviewer

^CHYRON_JULIAN_SELF
@JULIAN_VANE taps his platinum signet ring against the armrest of {armchair_w_zone}, rolling the unlit $MONTECRISTO_CIGAR.

JULIAN_VANE
Helena held the treasury passwords. She spent six months fabricating panic so she could drain the liquidity pool.

>> p2_helena_rebuttal | part: 2 | axis: HELENA_CROSS<->INTERVIEWER | a_side: west
  blocking:
    @HELENA_CROSS: {visitor_chair_w_zone} seated, addressing_interviewer

^CHYRON_HELENA_SELF
@HELENA_CROSS adjusts her silver lapel pin. Her hand trembles as she grips the $WATER_GLASS in her lap.

HELENA_CROSS
I was printing compliance audits until eleven-thirty. Marcus drafted the offshore indemnity waivers. Marcus authorized the transfer.

>> p2_marcus_evasion | part: 2 | axis: MARCUS_THORNE<->INTERVIEWER | a_side: north
  blocking:
    @MARCUS_THORNE: {exec_at_desk_zone} seated, addressing_interviewer

^CHYRON_MARCUS_SELF
@MARCUS_THORNE smiles patronizingly, capping his $FOUNTAIN_PEN over the $LEGAL_PAD on the desk.

MARCUS_THORNE
Attorney-client privilege prevents me from characterising their frantic phone calls. I was asleep in Woodstock. The board had full custody.

>> p2_broll_forked | part: 2 | mode: montage | veracity: embellished
shots:
  - Helena's version: Marcus standing near {window_zone} drafting waivers as &SHREDDER_RIBBONS cascade into paper waste bins
  - Julian's version: Helena illuminated by glowing monitors entering offshore SWIFT routing numbers at the terminal
  - Marcus's version: An empty Vermont porch swing rocking in the autumn dusk while sirens flash in distant Manhattan

Contradictory fragments cut in rapid syncopation, each partner framing the others.

>> p2_accusation | part: 2 | axis: JULIAN_VANE<->INTERVIEWER | a_side: east
  blocking:
    @JULIAN_VANE: {armchair_w_zone} seated, addressing_interviewer

@JULIAN_VANE leans hard forward in {armchair_w_zone}, glaring off-lens straight toward the unseen investigator.

JULIAN_VANE
If you want to know where the fourteen million went, check the lawyer's Cayman trust accounts.

>> p3_confrontation | part: 3 | axis: JULIAN_VANE<->INTERVIEWER | a_side: east
  blocking:
    @JULIAN_VANE: {armchair_w_zone} seated, addressing_interviewer

^CHYRON_JULIAN_SELF
Insert: On the sideboard at {drinks_cabinet_zone}, the black $ESCROW_RELEASE_BINDER lies open to the master authorization sheet.
Close on: The crisp ultraviolet &PURPLE_ESCROW_STAMP reading 'FUNDS CLEARED - CAYMAN OVERSEAS TRUST - 11:42 PM'.

INTERVIEWER (V.O.)
The escrow protocol required three simultaneous physical keys: your biometric token, Helena's security key, and Marcus's legal certificate. All three were seated in the terminal slot at 11:42 PM. Cyber intrusion is mathematically impossible.

JULIAN_VANE
Someone cloned my hardware token while I was at dinner. It's a setup.

>> p3_helena_freeze | part: 3 | axis: HELENA_CROSS<->INTERVIEWER | a_side: west
  blocking:
    @HELENA_CROSS: {visitor_chair_w_zone} seated, addressing_interviewer

^CHYRON_HELENA_SELF
@HELENA_CROSS's fingers freeze mid-air around the $WATER_GLASS in her lap. She swallows, her icy composure fracturing.

INTERVIEWER (V.O.)
Your signature is on line two, Ms. Cross. Executed in blue ballpoint at 11:42 PM.

HELENA_CROSS
I... I signed a stack of routine compliance documents before leaving. I didn't look at the routing header.

>> p3_recall_truth | part: 3 | mode: montage | veracity: true
shots:
  - > RECALL: p1_broll_shared/3 | delta: same mahogany suite at 11:42 PM — Julian, Helena, and Marcus standing shoulder-to-shoulder around {drinks_cabinet_zone}, all three physical keys plugged in, three pens signing the $ESCROW_RELEASE_BINDER beneath the &PURPLE_ESCROW_STAMP | veracity: true
  - &SHREDDER_RIBBONS churning in the industrial bin as Marcus feeds compliance ledgers by hand into the blades

The reconstructed truth: all three co-conspirators in the room together executing the midnight transfer.

>> p3_marcus_silence | part: 3 | axis: MARCUS_THORNE<->INTERVIEWER | a_side: north
  blocking:
    @MARCUS_THORNE: {exec_at_desk_zone} seated, addressing_interviewer

^CHYRON_MARCUS_SELF
@MARCUS_THORNE grips his $FOUNTAIN_PEN frozen over the $LEGAL_PAD on the desk. His grandfatherly smile remains locked in place.

INTERVIEWER (V.O.)
Mr. Thorne? Your bar registry certificate authenticated the transfer at 11:42 PM from this suite.

@MARCUS_THORNE says nothing. A micro-twitch pulses at the corner of his left eye. Total dead silence.

>> p4_verified_julian | part: 4 | axis: JULIAN_VANE<->INTERVIEWER | a_side: east
  blocking:
    @JULIAN_VANE: {armchair_w_zone} seated, addressing_interviewer

^CHYRON_JULIAN_VERIFIED
Insert: On {drinks_cabinet_zone}, the $ESCROW_RELEASE_BINDER displays Julian's bold ink flourish beside the &PURPLE_ESCROW_STAMP.
@JULIAN_VANE recoils backward into {armchair_w_zone}, crushing the $MONTECRISTO_CIGAR against the armrest.

JULIAN_VANE
We built that company. We were entitled to protect our equity before the market collapsed.

>> p4_verified_helena | part: 4 | axis: HELENA_CROSS<->INTERVIEWER | a_side: west
  blocking:
    @HELENA_CROSS: {visitor_chair_w_zone} seated, addressing_interviewer

^CHYRON_HELENA_VERIFIED
@HELENA_CROSS clenches the $WATER_GLASS in her lap with white knuckles, water sloshing against the crystal as her hands shake violently.

HELENA_CROSS
Julian promised the Cayman trust was an employee severance hedge. He lied to all of us.

>> p4_verified_marcus | part: 4 | axis: MARCUS_THORNE<->INTERVIEWER | a_side: north
  blocking:
    @MARCUS_THORNE: {exec_at_desk_zone} seated, addressing_interviewer

^CHYRON_MARCUS_VERIFIED
@MARCUS_THORNE abruptly snaps his $FOUNTAIN_PEN shut against the $LEGAL_PAD on the desk. He looks off-camera to an unseen legal aide, glaring.

MARCUS_THORNE
Turn that off. Turn the camera off now.

>> p4_aftermath_card | part: 4 | mode: montage | veracity: true
shots:
  - the empty executive suite in dead silence, &SHREDDER_RIBBONS scattered across the carpet, the $ESCROW_RELEASE_BINDER lying open beneath cold studio lights

The camera lingers on Marcus as he fumbles to stand. The audio cuts to dead room tone.

Card: "On November 12, 2024, Julian Vane, Helena Cross, and Marcus Thorne were convicted of conspiracy to commit wire fraud. Fourteen point two million dollars remains unrecovered."

FADE OUT.
