Title: THE BLIND WEDGE
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: security_cam
Global Style: Cinematic

/*== CAST ==
@KAHN
dna: Sallow skin under harsh monitor glow, heavy dark circles beneath sunken gray eyes, thinning silver hair combed flat, sharp hawk nose, thin dry lips, slightly hunched shoulders from decades of video forensics.
presence: on_camera
sex: male
age: 50s
voice: Low, dry, clinical baritone with steady rhythmic cadence.wav
wardrobe_default: Worn charcoal wool cardigan over rumpled off-white poplin shirt, loosened navy knit tie, gray slacks with chalk dust at the knees.
engine: Obsessive drive to reduce chaotic human deception to immutable physical and mathematical proofs.
tics: Tapping the side of a brass stopwatch against the metal console desk in rhythmic 12-beat increments; Squinting one eye while freeze-framing timecodes
mask_crack: A sharp, breathless intake of air when the frame counter ticks one frame past the predicted transit interval.
gait: Methodical, deliberate, heavy heel-strike pacing around the analysis terminal.
business_default: Scrubbing jog-shuttle dial on $INVESTIGATOR_TERMINAL with left hand while logging frame counts on $NOTEPAD with $BALLPOINT_PEN
softening_target: A battered photograph of his estranged daughter taped to the corner of the surveillance console.
voice_profile: Low, gravelly baritone, dry and clinical, speaking in clipped measurement units.

@VAUGHN
dna: Stocky build, square jaw, buzz-cut brown hair, rigid military posture, neutral impassive expression that never alters between feeds.
render_fidelity: below_noise_floor
presence: flashback_only
sex: male
age: 40s
voice: Flat institutional cadence with monotone pitch.wav
wardrobe_default: Standard navy industrial jumpsuit with Depository crest on left breast, steel-toed work boots, utility tool belt.
engine: Maintaining absolute, robotic symmetry in physical movement to evade behavioral suspicion.
tics: Rolling left shoulder slightly when shifting stance; Clenching right fist against thigh at regular intervals
mask_crack: A micro-hesitation in left-foot toe strike immediately after clearing the pillar shadow.
gait: Strict 112 steps-per-minute cadence, 0.60-meter stride length, mechanical consistency.
business_default: Holding a clipboard in the crook of left arm while conducting routine floor rounds.
softening_target: Checking a wrist chronometer reflexively before entering each camera zone.
voice_profile: Monotone, formal, flat institutional cadence.

== PROPS ==
$INVESTIGATOR_TERMINAL: Heavy industrial 4-channel CRT/LCD monitor console with jog-shuttle wheel, dual timecode displays, and video switcher buttons.
  placement: surface({center_floor}, center)

$NOTEPAD: Grid-lined forensic evidence ledger with handwritten timestamp tables, frame counts, and velocity formulas.
  placement: held(@KAHN)

$BALLPOINT_PEN: Stainless steel click ballpoint pen with black ink barrel.
  placement: held(@KAHN)

$CHRONOMETER_CALCULATOR: Digital forensic frame counter and split-second chronometer with luminous LED display.
  placement: surface({center_floor}, east_edge)

$STEEL_LOCKBOX: Heavy brushed-steel wholesale diamond transit lockbox with dual electronic keypad and tamper-evident seal.
  placement: surface({pillar_cover_n}, center)

$THERMOS: Dented stainless steel thermal coffee flask with screw-on drinking cup cap.
  placement: surface({center_floor}, west_edge)

== ZONES ==
{center_floor}
posture: standing
furniture: center floor area
facing: south

{crate_opening_zone}
posture: standing
furniture: crate opening zone area
facing: south

{pillar_cover_n}
posture: standing
furniture: pillar cover n area
facing: south

{pillar_cover_s}
posture: standing
furniture: pillar cover s area
facing: north

{shaft_e_zone}
posture: standing
furniture: shaft e zone area
facing: west

{shaft_w_zone}
posture: standing
furniture: shaft w zone area
facing: east

{barrel_cluster_ne}
posture: seated
furniture: barrel cluster ne area
facing: west

{barrel_cluster_sw}
posture: seated
furniture: barrel cluster sw area
facing: west

== SETS ==
#WHOLESALE_DIAMOND_DEPOSITORY
slug: INT. WHOLESALE DIAMOND DEPOSITORY - NIGHT
set_id: warehouse
desc: High-ceilinged industrial depository warehouse with exposed steel trusses, polished concrete flooring reflecting fluorescent overheads, and a central load-bearing steel pillar dividing the sorting floor and secure transit zones. Heavy security mesh cages line the perimeter.
size_m: [18.0, 13.0, 5.0]
zones: {center_floor}, {crate_opening_zone}, {pillar_cover_n}, {pillar_cover_s}, {shaft_e_zone}, {shaft_w_zone}, {barrel_cluster_ne}, {barrel_cluster_sw}
walls:
  north: weathered corrugated metal wall
  south: weathered corrugated metal wall
  east: weathered corrugated metal wall
  west: weathered corrugated metal wall
lighting:
  key: warm fluorescent
  fill: 4000K
  contrast: 3:1
  palette: atmospheric moody shadows
  film: Kodak Vision3 500T

== CAMERAS ==
%CAM_01_NORTH_INVENTORY
mount: wall(north, {crate_opening_zone}), height_m: 3.8
lens: 3.6mm fixed focal, tilt: -35 deg, vertical 9:16 orientation
mode: color_lowlight
degradation: 720p, 12fps, h264_macroblocking, low-bitrate compression artifacts, chroma noise in shadow gradients
osd: "CAM 01 [N-SORT] | %H:%M:%S:%f | REC"

%CAM_02_PILLAR_EAST
mount: wall(east, {pillar_cover_n}), height_m: 2.8
lens: 2.8mm wide-angle, tilt: -20 deg, vertical 9:16 orientation
mode: ir_nightvision
degradation: 480p, 12fps, monochrome IR bloom, high sensor grain, interlaced scan lines, edge blur
osd: "CAM 02 [E-PILLAR] | %H:%M:%S:%f | IR AUTO"

%CAM_03_SOUTH_CORRIDOR
mount: wall(south, {center_floor}), height_m: 3.2
lens: 6.0mm narrow telephoto, tilt: -15 deg, vertical 9:16 orientation
mode: color_lowlight
degradation: 720p, 12fps, timestamp desync jitter (+0.08s baseline offset burned to OSD), h264 quantization blocking
osd: "CAM 03 [S-AISLE] | %H:%M:%S:%f | REC"

%CAM_04_OVERHEAD_TERMINAL
mount: ceiling(center, {pillar_cover_s}), height_m: 4.8
lens: 2.1mm fisheye, down-angle: -90 deg nadir, vertical 9:16 crop
mode: ir_nightvision
degradation: 1080p, 12fps, barrel distortion, IR vignetting at perimeter, 12fps hardware stutter
osd: "CAM 04 [NADIR-VAULT] | %H:%M:%S:%f | LIVE"

==*/

#WHOLESALE_DIAMOND_DEPOSITORY

> CARD: Recovered surveillance recordings, Depository Vault 4. Case: Grand Larceny Review. Investigator: J. Kahn.

>> baseline_terminal | part: 1 | cam: %CAM_03_SOUTH_CORRIDOR | timestamp: 03:01:10
  blocking:
    @KAHN: {center_floor} standing, reviewing

Under cold fluorescents, @KAHN stands at the {center_floor} console, scrubbing $INVESTIGATOR_TERMINAL beside his $THERMOS. Feeds stretch past {shaft_e_zone}.

KAHN
(low, clinical)
Four synchronized feeds. Hardware NTP timecode locked. One point two meters behind the central pillar is the only unmonitored blind wedge on the floor.

>> north_aisle_view | part: 1 | cam: %CAM_01_NORTH_INVENTORY | timestamp: 03:03:25
  blocking:
    (empty)

The north sorting aisle lies still across {crate_opening_zone}, {shaft_w_zone}, and {barrel_cluster_ne}.

Insert: $INVESTIGATOR_TERMINAL Monitor 01 — 22:12:04:00. Recorded playback shows supervisor @VAUGHN pacing at a strict 112 steps per minute.

>> pillar_wedge_view | part: 1 | cam: %CAM_02_PILLAR_EAST | timestamp: 03:05:40
  blocking:
    (empty)

The IR beam covers {pillar_cover_n}. On the concrete base sits $STEEL_LOCKBOX.

Insert: $INVESTIGATOR_TERMINAL Monitor 02 — 22:14:31:00. Recorded playback reveals a three-frame luminance flicker in the pillar shadow.

>> velocity_calibration | part: 2 | cam: %CAM_03_SOUTH_CORRIDOR | timestamp: 03:07:15
  blocking:
    @KAHN: {center_floor} standing, annotating

@KAHN clicks $CHRONOMETER_CALCULATOR, scribbling velocity formulas onto $NOTEPAD with his $BALLPOINT_PEN.

KAHN
Five warehouse workers crossed the two-point-four-meter blind arc. Every one exited in twenty-two to twenty-four frames. Exactly one point eight seconds at constant walking momentum.

>> split_playback_review | part: 2 | cam: %CAM_04_OVERHEAD_TERMINAL | timestamp: 03:09:30
  blocking:
    @KAHN: {center_floor} standing, freeze_framing

From high nadir, @KAHN freeze-frames dual timecodes on the terminal display.

Insert: $INVESTIGATOR_TERMINAL split-view — Monitor 01 shows @VAUGHN entering {pillar_cover_n} at 22:14:30:08. Monitor 03 shows @VAUGHN exiting past {barrel_cluster_sw} at raw OSD 22:14:32:58.

KAHN
Raw OSD reads thirty-two point five eight. Deduct the zero point zero eight second hardware lead — true exit is twenty-two fourteen thirty-two point five zero. Two point four two seconds. Six frames behind trajectory.

>> nadir_geometry | part: 3 | cam: %CAM_04_OVERHEAD_TERMINAL | timestamp: 03:11:20
  blocking:
    @KAHN: {center_floor} standing, measuring

@KAHN traces the floor grid over {pillar_cover_s}.

Insert: $INVESTIGATOR_TERMINAL Monitor 04 — Overhead fisheye at 22:14:31:00. In recorded playback, @VAUGHN approaches the pillar along a straight, unhesitating trajectory.

KAHN
Zero hesitation on entry. To lose six frames across two meters without stutter-stepping, a human must come to a dead stop for half a second.

>> lockbox_inspection | part: 3 | cam: %CAM_02_PILLAR_EAST | timestamp: 03:12:50
  blocking:
    (empty)

The empty {pillar_cover_n} alcove holds $STEEL_LOCKBOX in static silence.

KAHN
(over console mic)
Dual magnetic latches on the lockbox take zero point four five seconds to release. Just enough to slide four kilos of uncut diamonds into a vest harness.

>> exit_shift_inspection | part: 3 | cam: %CAM_03_SOUTH_CORRIDOR | timestamp: 03:13:45
  blocking:
    @KAHN: {center_floor} standing, magnifying

@KAHN zooms in on @VAUGHN's exit frames on $INVESTIGATOR_TERMINAL, spotting an altered gait geometry.

>> biomechanical_proof | part: 4 | cam: %CAM_03_SOUTH_CORRIDOR | timestamp: 03:14:50
  blocking:
    @KAHN: {center_floor} standing, calculating

@KAHN writes the final delta on $NOTEPAD with $BALLPOINT_PEN.

Insert: $INVESTIGATOR_TERMINAL Monitor 03 — Exit frame vector overlay at 22:14:33:00.

KAHN
Before the pillar, knee flexion was eighteen point four degrees. On exit, twenty-one point six degrees. A three point two degree shift and deeper mat deflection under thirty-nine newtons of joint load. Exactly four kilos of diamonds.

>> audit_conclusion | part: 4 | cam: %CAM_03_SOUTH_CORRIDOR | timestamp: 03:15:30
  blocking:
    @KAHN: {center_floor} standing, packing

@KAHN closes $NOTEPAD. The math is absolute.

> SIGNAL LOST.

> CARD: Insurance claim 884-D rejected. Shift supervisor Vaughn arrested 04:15 hours. 4.00 kilograms of uncut diamonds recovered from vehicle lining. Case closed.

> FADE OUT.
