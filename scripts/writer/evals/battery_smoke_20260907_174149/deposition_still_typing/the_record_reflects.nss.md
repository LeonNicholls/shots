Title: THE RECORD REFLECTS
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: deposition
Global Style: Cinematic

/*== CAST ==
@CROSS
dna: Sharp angular features, steely gray eyes, impeccably parted slicked-back raven hair, upright predator-like posture, tailored charcoal wool two-piece suit with crisp white silk blouse.
presence: on_camera
sex: female
age: 40s
voice: voices/cross_calculating_female.wav
wardrobe_default: Tailored charcoal two-piece wool suit, pressed white silk spread-collar blouse, silver cuff links, discreet gold wristwatch.
engine: Cold, surgical precision to trap the witness through procedural inevitability and unassailable documentary traps.
tics: Slowly uncapping and capping a heavy fountain pen with rhythmic precision; Fixing unblinking eye contact while turning exhibit pages without looking down
mask_crack: A micro-tightening of the jaw and subtle lower-lid narrowing when opponent makes a fatal misstep.
gait: Deliberate heel-to-toe stride with absolute center of gravity and stillness when seated.
business_default: Neatly aligning exhibit corners with fingertips and tracing transcript line numbers with a fountain pen
softening_target: Feigned procedural weariness to disarm deponent into underestimating her sharpness.
voice_profile: Low, clipped, articulate mid-Atlantic cadence; crystal-clear diction with flat, unhurried terminal inflections.

@VAUGHN
dna: Silvering temple hair groomed back, furrowed brow over hyper-vigilant dark eyes, rigid defensive posture with square shoulders, bespoke midnight-blue suit slightly strained around collar.
presence: on_camera
sex: male
age: 50s
voice: voices/vaughn_strained_baritone.wav
wardrobe_default: Bespoke midnight-blue Italian wool suit, spread-collar French cuff dress shirt, maroon silk tie loosened two millimeters, gold signet ring.
engine: Aggressive corporate entitlement and desperate need to maintain untouchable executive plausible deniability under oath.
tics: Adjusting collar and necktie when confronted with timestamps; Tapping gold signet ring against crystal water tumbler during long pauses
mask_crack: Rapid swallow followed by an uncontrolled glance toward the stenographer's silent mechanical keyboard.
gait: Stiff-legged, heavy-heeled walk projecting dominance, shifting weight forward aggressively when leaning across the table.
business_default: Rotating water tumbler on cardboard coaster and checking heavy gold wristwatch.
softening_target: Nostalgic pride in building company infrastructure from scratch.
voice_profile: Resonant baritone with underlying rasp, clipped aggressive rhythm that accelerates under cross-examination.

@WEISS
presence: voice_only
voice: voices/weiss_corporate_objection.wav
voice_profile: Fast, authoritative nasal baritone trained in rapid-fire evidentiary objections.
engine: Frantic damage control to shield client from self-incrimination while maintaining procedural posture.
audio_bed:
  actual: Heavy breathing and muffled panicky paper shuffle just off-camera left
  claimed: Subtle rustling of legal pads and pen clicks just off-camera left

@STENOGRAPHER_MAE
presence: voice_only
voice: voices/stenographer_mae_monotone.wav
voice_profile: Flat, clear, rhythmic monotone completely devoid of emotional inflection.
engine: Inflexible, robotic fidelity to recording every syllable and acoustic event under statutory oath.
audio_bed:
  actual: Continuous relentless stenotype keystroke bed clicking without pause even during off-record breaks
  claimed: Continuous high-speed rhythmic mechanical stenotype keystroke bed (225 wpm) clicking at 3.5 Hz

== PROPS ==
$EXHIBIT_01_STIPULATION: Standard legal deposition notice and dual-custody stenographic engagement stipulation, marked with white-and-red 'EXHIBIT 1' sticker in corner, bearing clause 4.b.
  placement: surface({table_center_zone}, center)
  role: solving_clue
  clue: true

$EXHIBIT_02_TELEMETRY_LOG: Printed system server log showing 04:12 AM turbine telemetry purge with red 'EXHIBIT 2' sticker.
  placement: surface({attorney_seat_zone}, front_left)
  role: exhibit

$EXHIBIT_03_REALTIME_TRANSCRIPT: Folded legal transcript paper with live printed timecode lines 140-165, stamped with yellow 'EXHIBIT 3' sticker.
  placement: surface({attorney_seat_zone}, front_right)
  role: exhibit

$EXHIBIT_04_CERTIFICATION_PAGE: Official State Board of Court Reporting Certification sheet with gold foil notary seal, reporter signature, and stamped time boundary 10:00 AM - 10:45 AM, marked 'EXHIBIT 4'.
  placement: surface({attorney_seat_zone}, center)
  role: exhibit

$WATER_TUMBLER: Heavy faceted crystal water tumbler filled with ice water and lemon wedge, condensation sweating onto cork coaster.
  placement: surface({deponent_seat_zone}, right)

$FOUNTAIN_PEN: Black lacquer and rhodium fountain pen with screw-on cap, glinting under recessed LED track lighting.
  placement: held(@CROSS)

$LEGAL_PAD: Yellow legal pad bound in brown leather portfolio with handwritten chronological notes.
  placement: surface({attorney_seat_zone}, center)

$DEFENSE_BALLPOINT_PEN: Silver retractable ballpoint pen pairing with legal pad.
  placement: surface({deponent_seat_zone}, left)

== ZONES ==
{attorney_seat_zone}
posture: seated
furniture: High-back black leather executive chair at north head of table
facing: south
wall: north
role: primary_seating

{deponent_seat_zone}
posture: seated
furniture: High-back black leather executive chair at south end of table
facing: north
wall: south
role: primary_seating

{table_center_zone}
posture: seated
furniture: Polished dark walnut conference table surface with built-in pop-up connectivity bays
facing: north
wall: north
role: primary_surface

{door_zone}
posture: standing
furniture: Flush solid core walnut door on north wall
facing: south
wall: north
role: entrance

== SETS ==
#LAW_FIRM_DEPOSITION_SUITE
slug: INT. LAW FIRM DEPOSITION SUITE - DAY
set_id: deposition_suite_14a
desc: High-end corporate law firm deposition conference room. Center features a 4.0m long rectangular dark walnut conference table aligned on the north-south axis. Slate gray acoustic wall panels, floor-to-ceiling glass wall on the east side overlooking high-rises. North end seats examining attorney Cross; south end seats deponent Vaughn across the table proscenium.
size_m: [6.5, 8.0, 3.0]
zones: {attorney_seat_zone}, {deponent_seat_zone}, {table_center_zone}, {door_zone}
walls:
  north: Matte slate-gray acoustic panels with subtle wood vertical slats, brushed steel clock mounted at 2.4m, flush concealed solid core door.
  south: Matching slate-gray acoustic panels with integrated credenza holding water carafes and file boxes.
  east: Floor-to-ceiling double-glazed exterior window wall overlooking towering high-rise skyline with adjustable vertical blinds.
  west: Frosted glass architectural partition looking into the interior hallway, credenza with printer and legal box storage.
lighting:
  key: Recessed 4000K neutral white LED overhead downlights creating crisp rim on dark suits
  fill: Soft diffuse daylight bouncing from east window wall
  contrast: 3:1
  palette: Slate gray, polished walnut, crisp paper white, deep navy, subtle gold accents
  film: Fujifilm Superia 400

==*/

#LAW_FIRM_DEPOSITION_SUITE

Past the closed walnut door at {door_zone}, cold morning light filters through the eastern glass wall across the dark walnut table. Along the central Z-axis, @CROSS sits upright at {attorney_seat_zone}, fountain pen poised above $LEGAL_PAD, beside folders for $EXHIBIT_03_REALTIME_TRANSCRIPT and $EXHIBIT_04_CERTIFICATION_PAGE. Four meters south, @VAUGHN sits rigid in high-back leather at {deponent_seat_zone}, clicking $DEFENSE_BALLPOINT_PEN before setting it beside $WATER_TUMBLER.

>> part1_swear_in | part: 1 | axis: CROSS<->VAUGHN | a_side: east | on_air: true
  blocking:
    @CROSS: {attorney_seat_zone} seated
    @VAUGHN: {deponent_seat_zone} seated

The rhythmic mechanical keystrokes of @STENOGRAPHER_MAE click steadily from off-camera right.

CROSS
Dr. Vaughn, you remain under statutory oath.

VAUGHN
Understood, counsel.

CROSS
Marking this standard dual-custody deposition notice and reporting stipulation as Exhibit 1.

@CROSS slides $EXHIBIT_01_STIPULATION across the dark walnut surface into {table_center_zone}.

INSERT SHOT:
CLOSE ON $EXHIBIT_01_STIPULATION. A red "EXHIBIT 1" sticker marks paragraph 4.b: *Dual-Custody Continuous Transcription Protocol*.

>> part1_foundation | part: 1 | axis: CROSS<->VAUGHN | a_side: east | on_air: true
  blocking:
    @CROSS: {attorney_seat_zone} seated
    @VAUGHN: {deponent_seat_zone} seated

CROSS
On October 14th, turbine telemetry logs were wiped at four twelve in the morning. Where were you?

VAUGHN
I was asleep in bed at home until eight thirty. I never authorized or knew of any safety telemetry purge before nine in the morning.

CROSS
And you understand that under Exhibit 1, every syllable spoken in this room is captured verbatim under penalty of perjury?

VAUGHN
(smirking)
Of course. We have nothing to hide.

>> part2_lock_in | part: 2 | axis: CROSS<->VAUGHN | a_side: east | on_air: true
  blocking:
    @CROSS: {attorney_seat_zone} seated
    @VAUGHN: {deponent_seat_zone} seated

CROSS
To be certain: you never spoke to the night technician, and you never accessed the OMEGA-9 override?

VAUGHN
Never. Not at four twelve in the morning. Not ever.

WEISS (O.S.)
Counsel, my client has answered. We need a five-minute comfort recess. Go off the record.

CROSS
The record is paused.

>> part2_off_record_slip | part: 2 | axis: CROSS<->VAUGHN | a_side: east | on_air: false
  blocking:
    @CROSS: {attorney_seat_zone} seated
    @VAUGHN: {deponent_seat_zone} seated, leaning

@VAUGHN rotates $WATER_TUMBLER on its coaster, leaning in with an urgent, furious whisper.

VAUGHN
(whispering)
She has nothing. I ran the OMEGA-9 override from my home terminal over an encrypted tunnel at four twelve. There is no server trail.

CLOSE ON:
@VAUGHN freezes mid-breath. His eyes dart toward the corner.

The mechanical clatter of @STENOGRAPHER_MAE has NOT stopped. The rapid keystrokes click steadily through the silence.

VAUGHN (CONT'D)
(strained)
Why is she still typing? We are off the record!

@CROSS uncaps $FOUNTAIN_PEN with deliberate stillness, lifting $EXHIBIT_02_TELEMETRY_LOG.

CROSS
Marking the server telemetry purge log as Exhibit 2.

>> part3_the_readback | part: 3 | axis: CROSS<->VAUGHN | a_side: east | on_air: true
  blocking:
    @CROSS: {attorney_seat_zone} seated
    @VAUGHN: {deponent_seat_zone} seated

@CROSS slides $EXHIBIT_02_TELEMETRY_LOG across to {table_center_zone}, aligning it beside $EXHIBIT_01_STIPULATION.

CROSS
Madam reporter, please read back the deponent's sworn answer from Part 1 regarding his knowledge of the purge.

STENOGRAPHER_MAE (O.S.)
(monotone)
"Question: On October 14th, turbine telemetry logs were wiped at four twelve in the morning. Where were you? Answer: I was asleep in bed at home until eight thirty. I never authorized or knew of any safety telemetry purge before nine in the morning."

INSERT SHOT:
CLOSE ON $EXHIBIT_02_TELEMETRY_LOG. Red "EXHIBIT 2" sticker beside the bold entry: `04:12:00 AM - OMEGA-9 OVERRIDE EXECUTED VIA HOME VPN`.

>> part3_off_record_panic | part: 3 | axis: CROSS<->VAUGHN | a_side: east | on_air: false
  blocking:
    @CROSS: {attorney_seat_zone} seated
    @VAUGHN: {deponent_seat_zone} seated

WEISS (O.S.)
(panicked whisper)
Marcus, shut your mouth! Off the record!

VAUGHN
(hissing)
You told me recesses were protected!

>> part3_trap_sprung | part: 3 | axis: CROSS<->VAUGHN | a_side: east | on_air: true
  blocking:
    @CROSS: {attorney_seat_zone} seated
    @VAUGHN: {deponent_seat_zone} seated

CROSS
We are on the record. Which statement is the truth, Dr. Vaughn: your sworn testimony that you were asleep, or your admission that you executed the OMEGA-9 override at four twelve?

CLOSE ON:
@VAUGHN swallows hard. Sweat beads at his temples. The stenotype keys hover in mid-air as his answer hangs in dead silence.

>> part4_the_record_reflects | part: 4 | axis: CROSS<->VAUGHN | a_side: east | on_air: true
  blocking:
    @CROSS: {attorney_seat_zone} seated
    @VAUGHN: {deponent_seat_zone} seated

VAUGHN
(hoarse)
On advice of counsel... I invoke my Fifth Amendment privilege.

@CROSS sets down $FOUNTAIN_PEN and places $EXHIBIT_03_REALTIME_TRANSCRIPT and $EXHIBIT_04_CERTIFICATION_PAGE at {table_center_zone}.

CROSS
Too late for the Fifth, Doctor. Deposition Suite 14A has an acoustic isolation rating of STC 55. The stenotype frequency stamp proves the confession at ten twenty-four originated solely from your voice.

INSERT SHOT:
ECU on $EXHIBIT_01_STIPULATION and $EXHIBIT_04_CERTIFICATION_PAGE. Paragraph 4 states: *Stenographer shall maintain continuous verbatim record through all recesses unless examiner executes written release.*

CROSS (CONT'D)
Your counsel signed the continuous dual-custody stipulation in Exhibit 1. Exhibit 3 marks your confession at lines 142 through 158. Exhibit 4 is the certified seal.

CROSS (CONT'D)
Let the record reflect the deponent has confessed to felony destruction of records under certified seal.

The mechanical keystrokes of @STENOGRAPHER_MAE strike one final sharp cadence.

Silence settles over the dark walnut table. @VAUGHN stares blankly ahead in total defeat.

FADE OUT.
