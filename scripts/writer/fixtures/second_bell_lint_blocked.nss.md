Title: SECOND BELL
Author: Screenwriter Agent
Draft date: 2026-11-03
Format: NoosphereScreenplay v0.2
Genre: open_line
Global Style: Cinematic

/*== CAST ==
@DANA
dna: Sharp-featured, hyper-focused female crisis negotiator in her late 30s with olive skin, intense dark eyes, and a distinct small white scar bisecting her left eyebrow. Dark hair pulled back into a tight, unchanging low bun. Wears an identical tailored charcoal wool blazer over a dark crew-neck top and a sleek silver single-ear communications headset ($SILVER_HEADSET) across all four hours. Zero wardrobe changes, zero hair changes.
presence: on_camera
sex: female
age: 30s
voice: female_calm_authoritative_negotiator.wav
wardrobe_default: Tailored charcoal blazer, dark crew-neck undershirt, silver tactical headset ($SILVER_HEADSET) over right ear, small scar visible through left eyebrow.
engine: Methodical acoustic hunter who uses calm, maternal concession as bait to keep a killer on the line long enough to triangulate his exact physical vector.
tics: Tapping the tip of her $PEN silently against the rubber mute key on $SPEAKERPHONE; Slight narrowing of her scarred left eyebrow when isolating low-frequency audio bleed
mask_crack: Her left thumb involuntarily traces the small scar through her left eyebrow while her breath catches for half a second when the 9:00 PM chime arrives on the phone BEFORE the window.
gait: Controlled, predatory slow pacing along the Z-axis between the foreground console, mid-room rack, and background window/door; weight balanced on the balls of her feet.
business_default: Adjusting the silver boom of her $SILVER_HEADSET, logging millisecond delay values in $NOTEPAD with $PEN, and riding the hardware mute switch on $SPEAKERPHONE
softening_target: Speaks in a quiet, confessional cadence about her own exhaustion and past failures to make @GIDEON feel he is dominating the psychological tempo.
voice_profile: Measured, velvety contralto; warm and yielding when unmuted, razor-sharp and clinical when muted.

@GIDEON
presence: voice_only
voice: male_calculated_low_baritone.wav
voice_profile: Close-mic'd, intimate baritone with telephony band-pass filtering (300Hz-3.4kHz), unhurried and chillingly polite.
engine: Sadistic cat-and-mouse stalker using a fabricated hostage standoff to pin the negotiator to her desk while he walks the final four blocks to her covert listening post.
audio_bed:
  actual: Open-air urban street acoustics filtered through a low-cut cardioid mic: the 131 Hz + 397 Hz St. Jude Cathedral bronze bell tolling on the hour with shrinking Time-of-Arrival delay (+500ms at 6PM, +300ms at 7PM, +150ms at 8PM, 0ms at 9PM), faint grit of shoe leather on wet pavement, and sodium-vapor ballast buzz outside the listening post.
  claimed: Subterranean industrial foundry vault 6.5 miles away: a steady 60 Hz diesel generator hum (actually played from a pocket loop device) and claustrophobic concrete room tone.

== PROPS ==
$SPEAKERPHONE: A rugged black tactical full-duplex conference speakerphone unit with a glowing red/green LED mute toggle button and braided coiled cord.
  persists: true
  placement: surface({ACTOR_A_office_desk_2p_zone}, center)

$WAVEFORM_MONITOR: A dual-trace digital forensic audio oscilloscope monitor displaying two synchronized waveform tracks (Ch1 ROOM / Ch2 LINE) with a millisecond delta readout counter.
  persists: true
  placement: surface({ACTOR_A_office_desk_2p_zone}, left)

$DECIBEL_METER: A rack-mounted analog-digital hybrid VU and spectral peak decibel meter with LED bar-graph columns peaking at 131 Hz.
  persists: true
  placement: surface({ACTOR_A_office_desk_2p_zone}, right)

$SILVER_HEADSET: A sleek brushed-silver single-ear professional communications headset with a thin articulated boom microphone.
  persists: true
  placement: held(@DANA)

$NOTEPAD: A yellow legal forensic notepad marked with handwritten acoustic time-of-arrival columns (6:00: +500ms / 7:00: +300ms / 8:00: +150ms) and concentric street-block radii.
  persists: true
  placement: surface({ACTOR_A_office_desk_2p_zone}, center_right)

$PEN: A matte-black metal precision ballpoint pen held in @DANA's right hand.
  persists: true
  placement: held(@DANA)

$COFFEE_CUP: A dark ceramic mug half-filled with black coffee sitting beside the mixing console.
  persists: true
  placement: surface({ACTOR_A_office_desk_2p_zone}, far_left)

== ZONES ==
{acoustic_baffle_south_anchor_zone}
posture: standing
furniture: acoustic baffle south anchor zone area
facing: south

{acoustic_baffle_west_anchor_zone}
posture: standing
furniture: acoustic baffle west anchor zone area
facing: south

{actor_a_zone}
posture: seated
furniture: actor a zone area
facing: north

{actor_a_monologue_zone}
posture: standing
furniture: actor a monologue zone area
facing: south

{actor_a_office_desk_2p_zone}
posture: seated
furniture: actor a office desk 2p zone area
facing: north

{actor_a_threshold_2p_zone}
posture: standing
furniture: actor a threshold 2p zone area
facing: south

{actor_b_zone}
posture: seated
furniture: actor b zone area
facing: north

{actor_b_office_desk_2p_zone}
posture: seated
furniture: actor b office desk 2p zone area
facing: north

== SETS ==
#FBI_LISTENING_POST
slug: INT. FBI LISTENING POST - DUSK TO NIGHT (CONTINUOUS 4-HOUR SPAN)
set_id: fbi_listening_post
desc: A cramped, claustrophobic FBI covert surveillance listening post converted from an upper-floor urban loft two blocks from St. Jude Cathedral. Slatted aluminum venetian blinds on the tall window cast sharp linear light bars across folding console tables packed with reel-to-reel audio decks, dual-trace waveform monitors, 19-inch equipment racks, and tangled coaxial cables. Across the four-hour timeline, the exterior light filtering through the blinds shifts progressively from 6:00 PM warm amber dusk, to 7:00 PM cool cobalt blue hour, to 8:00 PM deep twilight, to 9:00 PM harsh sodium-orange streetlight. Zero reflective mirrors or glass surfaces showing a second face.
size_m: [6.4, 7.4, 3.2]
zones: {actor_a_office_desk_2p_zone}, {actor_a_monologue_zone}, {actor_a_threshold_2p_zone}, {acoustic_baffle_west_anchor_zone}, {acoustic_baffle_south_anchor_zone}
walls:
  north: Reinforced steel blast vault doorway flanked by conduit runs and industrial warning signage
  south: Acoustic concrete wall dominated by an expansive evidence corkboard, case files, and connected pin-maps
  east: Continuous bank of high-density server rack towers with active status LEDs and vertical cable management
  west: Solid textured concrete wall mounted with analog patch panels, ventilation ducts, and junction boxes
lighting:
  key: high-contrast cinematic noir
  fill: 4000K
  contrast: 3:1
  palette: atmospheric moody shadows
  film: Kodak Vision3 500T

==*/

#FBI_LISTENING_POST

#FBI_LISTENING_POST

Warm 6:00 PM amber dusk slices through slatted aluminum venetian blinds across the cramped loft. On the foreground console at {actor_a_office_desk_2p_zone}, the green LED ring on the $SPEAKERPHONE pulses beside the dual-trace $WAVEFORM_MONITOR, the rack-mounted $DECIBEL_METER, a yellow $NOTEPAD, and a dark ceramic $COFFEE_CUP half-filled with cold black coffee.

>> dusk_standoff | part: 1 | axis: DANA<->$SPEAKERPHONE | a_side: north
  blocking:
    @DANA: {actor_a_office_desk_2p_zone} seated, listening

@DANA sits in her console chair at {actor_a_office_desk_2p_zone} in her tailored charcoal wool blazer, a small white scar bisecting her left eyebrow. She adjusts the brushed-silver boom of her $SILVER_HEADSET with her left hand while her right hand holds a matte-black $PEN poised over the $NOTEPAD.

GIDEON (V.O.)
(through speakerphone, band-pass filtered)
Six o'clock, Dana. I've been locked inside this sub-basement concrete vault at the St. Jude Maritime Foundry since five-thirty. Six and a half miles of waterfront between us, a dead-man's switch in my palm, and two million in bearer bonds due by nine.

DANA
I have Treasury on the secondary line, Gideon. Nobody is rushing this. Tell me you and the hostage still have air down there.

GIDEON (V.O.)
Just the diesel generator hum and four feet of reinforced foundation. I don't move until the wire clears.

Outside the venetian blinds, the bronze bourdon bell of St. Jude Cathedral tolls six times. A faint concentric ripple shivers across the black surface of the $COFFEE_CUP.

>> first_bell_anomaly | part: 1 | axis: DANA<->$WAVEFORM_MONITOR | a_side: east
  blocking:
    @DANA: {actor_a_office_desk_2p_zone} seated, analyzing

Half a second after each outdoor toll hits the window glass, @GIDEON exhales into his mic—and the exact same chime bleeds through the $SPEAKERPHONE.

Seated at {actor_a_office_desk_2p_zone}, @DANA leans toward the monitors as her scarred left eyebrow narrows.

INSERT SHOT: The $WAVEFORM_MONITOR displays Channel 1 ROOM in green and Channel 2 LINE in amber. Twin acoustic spikes lock in with a digital delta readout: `+500 ms`. Beside it, the $DECIBEL_METER peaks at `131 Hz` on the room mic and locks onto the `397 Hz` cracked-bell overtone—plus the `131 Hz` missing-fundamental harmonic—passing right through the telephony band-pass filter on the caller's line.

@DANA presses the red hardware mute key on the $SPEAKERPHONE with the tip of her $PEN and writes `+500ms / 6:00 PM` on the $NOTEPAD.

DANA
(muted, whisper)
Three hundred and forty meters per second, minus one-fifty codec lag... You're not at the waterfront. You're two blocks away.

>> blue_hour_shift | part: 2 | axis: DANA<->{acoustic_baffle_west_anchor_zone} | a_side: west
  blocking:
    @DANA: {actor_a_office_desk_2p_zone} -> {acoustic_baffle_west_anchor_zone} standing, pacing

7:00 PM. Cool cobalt blue-hour light replaces the amber dusk through the blinds. @DANA unmutes the $SPEAKERPHONE, rises from her chair at {actor_a_office_desk_2p_zone}, and paces back along the Z-axis to stand at {acoustic_baffle_west_anchor_zone}, keeping her dark eyes fixed on the glowing console.

GIDEON (V.O.)
Seven o'clock. One hour gone, Dana. You're awfully quiet up there.

DANA
Just stretching my legs, Gideon. Trying to picture that foundry vault so I can keep my boss from ordering a tactical breach.

Outside, the 7:00 PM cathedral bell tolls seven deep strikes through the cobalt twilight.

>> shrinking_delta | part: 2 | axis: DANA<->$DECIBEL_METER | a_side: north
  blocking:
    @DANA: {acoustic_baffle_west_anchor_zone} -> {actor_a_office_desk_2p_zone} seated, returning

@DANA pivots from {acoustic_baffle_west_anchor_zone}, glides back down the Z-axis to {actor_a_office_desk_2p_zone}, and drops into her chair as the chime bleeds through the $SPEAKERPHONE noticeably faster behind the window strike.

CLOSE ON: The $WAVEFORM_MONITOR and $DECIBEL_METER. The green and amber traces converge tighter—delta readout: `+300 ms`. The spectral columns on the $DECIBEL_METER match the room's `131 Hz` fundamental against the line's crisp `397 Hz` passband overtone.

DANA
What was that metallic ring behind you just now?

GIDEON (V.O.)
(smoothly)
River barge horn echoing down the foundry intake shaft. Eyes on the wire transfer, Dana.

Seated at {actor_a_office_desk_2p_zone}, @DANA clicks the red mute switch on the $SPEAKERPHONE and uses her $PEN to draw a tighter concentric circle on the $NOTEPAD.

DANA
(muted, clinical)
Two hundred milliseconds closer in an hour. His gated cardioid mic only opens when he breathes—and he's not in a vault. He's walking toward me.

>> twilight_concession | part: 3 | axis: DANA<->{actor_a_monologue_zone} | a_side: south
  blocking:
    @DANA: {actor_a_office_desk_2p_zone} -> {actor_a_monologue_zone} standing, advancing

8:00 PM. Deep twilight bruised with early sodium-orange streetlight cuts through the slats. @DANA unmutes the $SPEAKERPHONE, brushes her fingers past the cold $COFFEE_CUP as she rises from her chair at {actor_a_office_desk_2p_zone}, and walks slowly down the Z-axis to stand at {actor_a_monologue_zone}.

DANA
(soft, exhausted)
Okay, Gideon. You broke the clock. I have the release authorization code right here, and I'm calling off the harbor teams.

GIDEON (V.O.)
(soft rhythmic exhale)
Smart girl. Read me the sequence.

>> columbo_pipe_trap | part: 3 | axis: DANA<->$SPEAKERPHONE | a_side: north
  blocking:
    @DANA: {actor_a_monologue_zone} -> {acoustic_baffle_south_anchor_zone} standing, pausing

@DANA steps from {actor_a_monologue_zone} to stand at {acoustic_baffle_south_anchor_zone}, facing the $SPEAKERPHONE across the length of the room while adjusting her $SILVER_HEADSET.

DANA
Just one small thing for my supervisor's audit log first. Press your phone casing against the vault's steel water pipe for three seconds so my recorder logs the foundry pump vibration.

GIDEON (V.O.)
Fine. Listen close.

A sharp metallic clink echoes through the $SPEAKERPHONE. Outside, the 8:00 PM bell tolls, joined by a passing municipal siren and a sudden roll of thunder.

INSERT SHOT: On the $WAVEFORM_MONITOR, the bell, the siren sweep, and the thunderclap cross-correlate across both channels with a pure VoIP codec lag of `+150 ms`—zero air-transit delta, proving @GIDEON is equidistant from the bell tower across the avenue—carrying the hollow ring of a cast-iron streetlamp pole.

@DANA stands three-quarter back at {acoustic_baffle_south_anchor_zone} as sodium-orange light slices across her scarred eyebrow. On the line, @GIDEON's breath catches in a sharp, involuntary gasp.

>> deep_night_inversion | part: 4 | axis: DANA<->{actor_a_threshold_2p_zone} | a_side: north
  blocking:
    @DANA: {acoustic_baffle_south_anchor_zone} -> {actor_a_threshold_2p_zone} standing, retreating

9:00 PM. Harsh sodium-orange streetlight floods the slats in deep night. @DANA backs steadily from {acoustic_baffle_south_anchor_zone} to stand by the heavy door at {actor_a_threshold_2p_zone}, her left thumb involuntarily tracing the white scar through her left eyebrow as the first 9:00 PM cathedral bell tolls.

INSERT SHOT: The $WAVEFORM_MONITOR flashes red as the amber Channel 2 LINE spike hits `-30 ms` BEFORE the green Channel 1 ROOM window spike—conducted at five thousand meters per second through the building's cathedral-facing ground vestibule water main fifty-one meters closer to the belfry than the damped rear loft window—while the $DECIBEL_METER locks onto the `131 Hz` room fundamental and `397 Hz` passband overtone.

Through the $SPEAKERPHONE—and echoing faintly up the concrete stairwell shaft below {actor_a_threshold_2p_zone}—the ground-floor lobby fire door clicks open.

GIDEON (V.O.)
(pitch rising, ragged)
Dana—read the code—

>> checkmate_killswitch | part: 4 | axis: DANA<->$SPEAKERPHONE | a_side: south
  blocking:
    @DANA: {actor_a_threshold_2p_zone} -> {actor_a_office_desk_2p_zone} seated, returning

@DANA shoots the heavy steel deadbolt at {actor_a_threshold_2p_zone}, then strides forward along the Z-axis to {actor_a_office_desk_2p_zone} and drops into her console chair beside the $SPEAKERPHONE and $NOTEPAD.

DANA
St. Jude's cracked bell rings at one-thirty-one hertz with a three-ninety-seven hertz overtone cutting right through your phone filter—six miles from the foundry shadow! That siren and thunderclap proved your gated mic is live, and at eight you touched the streetlamp across the avenue!

GIDEON (V.O.)
(panicked, hollow lobby echo)
Unlock the stairwell, Dana!

DANA
The nine o'clock chime hit your line thirty milliseconds before my rear window—because you're in my cathedral-side ground vestibule, and SWAT just sealed the lobby behind you!

Seated at {actor_a_office_desk_2p_zone}, @DANA sets down her $PEN, seizes the braided cord of the $SPEAKERPHONE, and yanks it hard from the jack. The glowing LED ring dies to black.

FADE OUT.
