Title: THE ROGUE LOWER THIRD
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: emergency_broadcast
Global Style: Cinematic

/*== CAST ==
@KATHERINE_VALE
dna: Sharp sculpted features, intense focused hazel eyes, perfectly set dark hair styled in a severe broadcast bob, upright posture with rigid spine; wearing a midnight-blue studio blazer with crisp white silk blouse, subtle studio makeup with slight perspiration under 5600K key lights.
render_fidelity: high_definition
presence: on_camera
sex: female
age: 40s
voice: Katherine_Vale_MidAtlantic_Anchor.wav
wardrobe_default: Tailored midnight-blue single-breasted studio blazer over a high-collar ivory silk blouse, magnetic lapel microphone clipped to left collar.
engine: Relentless commitment to journalistic integrity battling institutional cowardice under live network pressure.
tics: Subtle tightening of jaw muscle when prompter copy deviates; Index finger tapping against teleprompter foot pedal / desk surface; Brief swallow before delivering sanitized lines
mask_crack: A visible pause in vocal cadence followed by lowering her gaze from the teleprompter down to her desktop confidence monitor.
gait: Precision anchor posture: seated square to camera, minimal torso sway, controlled upper-body stillness calibrated for 9:16 vertical broadcast framing.
business_default: Holding $STUDIO_PEN over $SCRIPT_PAGES while glancing between teleprompter glass and confidence monitor
softening_target: A quiet catch in her throat when realizing the whistleblower is risking imprisonment to broadcast the truth.
voice_profile: Crisp, authoritative mid-Atlantic broadcast baritone with immaculate diction, shifting into taut, hushed urgency during off-air beats.

@MARCUS_CRANE
presence: voice_only
voice: Marcus_Crane_Intercom_Squawk.wav
voice_profile: Compressed intercom squawk, breathless, rapid-fire staccato with harsh low-pass filter.
engine: Frantic imperative to protect network licensing and avoid multimillion-dollar corporate defamation lawsuits at all costs.
audio_bed:
  actual: Clattering mechanical keyboard strikes, frantic overlapping voices shouting about graphics server overrides, intermittent comms feedback buzz
  claimed: Quiet sterile master control console tone

== PROPS ==
$SCRIPT_PAGES: Collated white broadcast script pages with black legal clearance stamps
  placement: surface({desk_zone}, center)

$STUDIO_PEN: Matte black stainless steel broadcast ballpoint pen
  placement: held(@KATHERINE_VALE)

$CONFIDENCE_MONITOR: 14-inch high-brightness SDI video monitor showing live broadcast with lower thirds
  placement: surface({desk_zone}, recessed_center)

$EARPIECE_RECEIVER: Coiled clear acoustic IFB tube and collar clip
  placement: held(@KATHERINE_VALE)

$WATER_TUMBLER: Heavy lowball studio water tumbler with mineral water
  placement: surface({desk_zone}, left)

== ZONES ==
{desk_zone}
posture: seated
furniture: Curved brushed-aluminum anchor desk with smoked-glass inlay and recessed confidence monitor
facing: south
wall: north
role: primary_anchor

{monitors_wall_zone}
posture: standing
furniture: 4-panel video wall display array
facing: south
wall: north
role: background_visual

{standing_wing_zone}
posture: standing
furniture: Standing presentation podium with 65-inch vertical touchscreen
facing: east
wall: west
role: secondary_presentation

{studio_entrance_zone}
posture: standing
furniture: Heavy studio door with sound lock threshold
facing: west
wall: east
role: entrance

== SETS ==
#NEWS_BROADCAST_STUDIO
slug: INT. NEWS BROADCAST STUDIO - NIGHT
set_id: broadcast_news_studio
desc: A sleek, soundproofed metropolitan broadcast news studio centered on a curved brushed-aluminum anchor desk. In the background, dark acoustic baffling panels are framed by vertical blue LED edge-lit glass louvers and four wall-mounted 55-inch broadcast monitors showing muted multi-feed mosaics. Suspended grid lighting provides crisp 5600K key and rim lights, casting a clinical, sterile glow over the desk surface.
size_m: [7.5, 6.5, 3.2]
zones: {desk_zone}, {monitors_wall_zone}, {standing_wing_zone}, {studio_entrance_zone}
walls:
  north: Dark grey micro-perforated acoustic panels framed by two vertical brushed-steel pillars with blue LED light ribbons, mounting a 2x2 matrix of 55-inch ultra-thin bezel studio monitors.
  south: Black soundproof acoustic curtains with floor cable conduits, housing the pedestal camera tracks and studio teleprompter positions.
  east: Heavy soundproof studio entrance door with red backlit 'ON AIR' tally box mounted at 2.2m height.
  west: Frosted architectural glass wall with backlight gradient and standing graphics wing.
lighting:
  key: 5600K daylight LED softbox at 45-degree frontal angle, providing clean wrap around anchor face
  fill: 3200K diffused fill panel from camera-left reducing harsh shadows
  contrast: 3:1
  palette: Studio navy blue, frosted glass cyan, clinical white key light, emergency amber accents
  film: Fujifilm Superia 400

== CAMERAS ==
%CAM_STUDIO_CLEAN
mount: pedestal(south, {desk_zone}), height_m: 1.35
lens: 50mm prime, portrait 9:16 vertical crop, eye-level tilt: 0
mode: broadcast_clean_1080p60

%CAM_STUDIO_TIGHT
mount: pedestal(south, {desk_zone}), height_m: 1.35
lens: 85mm prime, tight portrait framing on anchor chest and face
mode: broadcast_clean_1080p60

%FEED_CITY_HALL
mount: tripod(exterior_city_hall), height_m: 1.8
lens: 24-70mm zoom at 70mm, harsh press-corps lighting
mode: remote_sng_satellite_feed
degradation: 1080i, interlace comb artifacts, 150ms satellite latency, audio phase jitter
osd: "LIVE | CITY HALL ROTUNDA | FEED 04"

%FEED_REVENUE_OFFICE
mount: fixed_wall(city_treasury_lobby), height_m: 2.8
lens: 3.6mm wide security
mode: ir_nightvision_surveillance
degradation: 720p, 10fps, h264 macroblocking, high compression artifacts
osd: "MUNICIPAL ARCHIVE 02 - REC [08-14 22:58:12]"

== GRAPHICS ==
^BUG
kind: bug
position: top_left
style: Translucent white 'WNLS NEWS 24' logo with pulsing red 'LIVE' pip

^ALERT_BANNER
kind: alert_banner
position: top_center
style: Amber caution banner with bold black DIN 1451 font: 'DEVELOPING BREAKING SPECIAL REPORT'

^LOWER_THIRD
kind: lower_third
position: lower_third
style: Dual-tier broadcast slab (dark navy header / bright gold body text, stark Helvetica Bold)

^TICKER
kind: ticker
position: bottom
style: Continuous crawl ribbon with white uppercase text on solid black bar, red delimiter diamonds

^PIP
kind: pip
position: top_right
style: Picture-in-picture box framed in 2px white border displaying %FEED_CITY_HALL

==*/

#NEWS_BROADCAST_STUDIO

The studio monitor wall hums in cool navy blue. A single red tally light burns atop the main pedestal camera.

>> the_bulletin | part: 1 | on_air: true | cam: %CAM_STUDIO_CLEAN | gfx: ^BUG, ^ALERT_BANNER("SPECIAL REPORT: CITY INFRASTRUCTURE INQUIRY"), ^LOWER_THIRD("MAYOR VANCE DENIES CORRUPTION ALLEGATIONS"), ^TICKER("OFFICIAL STATEMENT: MAYOR DENIES ALL WATER INFRASTRUCTURE MISAPPROPRIATION CLAIMS")
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, addressing_lens

@KATHERINE_VALE rests her $STUDIO_PEN over the $SCRIPT_PAGES on the {desk_zone}. Behind her, the {monitors_wall_zone} pulses with muted news graphics. She finds the lens with immaculate anchor poise.

KATHERINE_VALE
Good evening. Mayor Arthur Vance has issued an absolute denial tonight regarding alleged financial irregularities in the city's three-hundred-million-dollar water modernization bond.

>> the_mutation | part: 1 | on_air: true | cam: %CAM_STUDIO_CLEAN | gfx: ^BUG, ^ALERT_BANNER("SPECIAL REPORT: CITY INFRASTRUCTURE INQUIRY"), ^LOWER_THIRD("MAYOR LIES — OFFSHORE TRANSFERS CONFIRMED"), ^PIP(%FEED_CITY_HALL), ^TICKER("OFFICIAL STATEMENT: MAYOR DENIES ALL WATER INFRASTRUCTURE MISAPPROPRIATION CLAIMS")
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, addressing_lens

On her inset $CONFIDENCE_MONITOR, the gold lower-third band snaps to new text. Katherine's jaw tightens. Her hazel eyes flicker down for a split-second, then lock back to the lens.

KATHERINE_VALE
The mayor insists that all municipal disbursements underwent strict independent oversight—

>> the_squawk | part: 1 | on_air: false | cam: %CAM_STUDIO_TIGHT | gfx: none
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, touching_earpiece

Off-air. The red tally light dies. @KATHERINE_VALE presses her $EARPIECE_RECEIVER with one finger.

MARCUS_CRANE (V.O.)
(intercom squawk)
Who typed that? Johnny, clear that chyron! It's a character generator typo. Katherine, stick to the vetted copy!

KATHERINE_VALE
(taut, low)
Marcus, my confidence monitor says offshore transfers. What did you just put under my chin?

MARCUS_CRANE (V.O.)
Nothing! Glitch in the CG buffer. We're back in three, two—

>> the_routing_crawl | part: 1 | on_air: true | cam: %CAM_STUDIO_CLEAN | gfx: ^BUG, ^LOWER_THIRD("MAYOR VANCE STATEMENT"), ^TICKER("CAYMAN ISLANDS ROUTING #882-901-VALKYRIE — $1,400,000 DEPOSIT TO MAYORAL ENTITY")
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, addressing_lens

On-air. The bottom ticker ribbon crawls a specific offshore routing number across the screen before the control room has even logged the wire copy. Katherine swallows, holding the lens with rigid composure.

>> the_split | part: 2 | on_air: true | cam: %CAM_STUDIO_CLEAN | gfx: ^BUG, ^ALERT_BANNER("SPECIAL REPORT"), ^LOWER_THIRD("INFRASTRUCTURE BOND: $4,200,000 EMBEZZLED TO CAYMAN SHELL"), ^PIP(%FEED_CITY_HALL), ^TICKER("WIRE TRANSFER 22:41 EST — SINKING FUND RESERVES DIVERTED TO PRIVATE ACCOUNT")
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, addressing_lens

Behind Katherine, the {monitors_wall_zone} mirrors %FEED_CITY_HALL. On her $CONFIDENCE_MONITOR, the lower third lists four point two million dollars in illicit transfers while she reads the sanitized prompt.

KATHERINE_VALE
City Hall spokespersons maintain that all infrastructure allocations remain fully solvent and compliant with state bond covenants.

>> the_treasury_feed | part: 2 | on_air: true | cam: %FEED_REVENUE_OFFICE | gfx: ^BUG, ^PIP(%FEED_REVENUE_OFFICE), ^TICKER("CITY TREASURY LEDGER AUDIT — CRYPTOGRAPHIC TRANSACTION MATCH VERIFIED")
  blocking:
    (empty)

The municipal surveillance feed: the Treasury archive vault. Green infrared glow over silent server racks flashing emergency amber.

>> the_unplugged_deck | part: 2 | on_air: false | cam: %CAM_STUDIO_TIGHT | gfx: none
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, checking_monitor

Off-air. @KATHERINE_VALE reaches across the {desk_zone} for her $WATER_TUMBLER and takes a measured sip to steady her voice. She gestures with her $STUDIO_PEN at the $CONFIDENCE_MONITOR.

KATHERINE_VALE
(hushed urgency)
Marcus, that's not a typo. That's the Treasury's live audit ledger crawling under my name.

MARCUS_CRANE (V.O.)
(frantic keyboard clatter)
We already unplugged Johnny's keyboard from the local network at 11:03! The character generator is completely disconnected! This is an upstream automated API injection bypassing our switcher entirely!

KATHERINE_VALE
Then someone is broadcasting verified evidence through our pipeline.

>> the_hash_leak | part: 2 | on_air: true | cam: %CAM_STUDIO_CLEAN | gfx: ^BUG, ^LOWER_THIRD("SIGNED CONFESSION HASH: SHA-256 d9f8a2... MUNICIPAL BRIBERY"), ^PIP(%FEED_CITY_HALL), ^TICKER("TIMESTAMP 22:58:12 — MAYOR ARTHUR VANCE PRIVATE EMAIL DISCLOSURE")
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, addressing_lens

On-air. The lower third displays the cryptographic hash of a mayoral email. On %FEED_CITY_HALL in the picture-in-picture, press floodlights abruptly flicker and die—

> SIGNAL LOST.

>> the_ultimatum | part: 3 | on_air: false | cam: %CAM_STUDIO_TIGHT | gfx: none
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, reading_pages

Off-air. @KATHERINE_VALE lifts the $SCRIPT_PAGES from the desk. Black legal clearance stamps line every margin. Past the dark {standing_wing_zone}, the red tally light mounted high at the {studio_entrance_zone} flashes warning pulses.

MARCUS_CRANE (V.O.)
(screaming over comms buzz)
Network legal just emailed mandatory disclaimer copy! Read it word for word or security will drag you off the floor! If we validate these leaks, the network gets sued for fifty million dollars!

KATHERINE_VALE
(voice tight)
The ledger hashes are authentic, Marcus. We're covering up a felony.

MARCUS_CRANE (V.O.)
Read the disclaimer, Katherine! In three, two—

>> the_corporate_read | part: 3 | on_air: true | cam: %CAM_STUDIO_CLEAN | gfx: ^BUG, ^ALERT_BANNER("STATION STATEMENT"), ^LOWER_THIRD("READ LINE 4 — THE AUDIT WAS SIGNED BY YOUR PRODUCER"), ^TICKER("WNLS RETRACTS UNAUTHORIZED CHYRON TRANSMISSIONS — FULL LEGAL DISCLAIMER FORTHCOMING")
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, addressing_lens

@KATHERINE_VALE straightens her spine and stares directly into the lens. Her knuckles whiten around her $STUDIO_PEN.

KATHERINE_VALE
WNLS News has received unauthorized signal transmissions. Station management clarifies that all accusations regarding Mayor Vance are entirely un-sub...

>> the_freeze | part: 3 | on_air: true | cam: %CAM_STUDIO_TIGHT | gfx: ^BUG, ^LOWER_THIRD("READ LINE 4 — THE AUDIT WAS SIGNED BY YOUR PRODUCER"), ^TICKER("TRANSACTION ID #009-8812 VERIFIED — MARCUS CRANE ESCROW SIGNATORY")
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, checking_monitor

Katherine's eyes drop to the $CONFIDENCE_MONITOR. The lower third crawling under her chin names her own executive producer as the escrow signatory. Her breath catches. She stops dead. Total silence hangs over live network air.

>> the_breach | part: 4 | on_air: false | cam: %CAM_STUDIO_TIGHT | gfx: none
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, touching_earpiece

Off-air. The earpiece shrieks with control-room chaos.

MARCUS_CRANE (V.O.)
(panicked, pleading)
Katherine, don't look at it! Finish the word! Say unsubstantiated and go to commercial! Say it!

KATHERINE_VALE
(quiet, icy)
You signed the escrow, Marcus.

MARCUS_CRANE (V.O.)
Kill her mic! Cut to black—

>> off_script | part: 4 | on_air: true | cam: %CAM_STUDIO_CLEAN | gfx: ^BUG, ^ALERT_BANNER("SPECIAL REPORT: LIVE CORRUPTION DISCLOSURE"), ^LOWER_THIRD("EVIDENCE: MAYOR VANCE & MARCUS CRANE OFFSHORE ESCROW"), ^TICKER("FULL LEDGER DUMP ARCHIVED TO PUBLIC DOMAIN — TRANSACTION HASHES 100% VERIFIED")
  blocking:
    @KATHERINE_VALE: {desk_zone} seated, addressing_lens

@KATHERINE_VALE pushes the $SCRIPT_PAGES aside and sets down her $STUDIO_PEN on the {desk_zone}. She squares her shoulders and looks straight into the camera lens.

KATHERINE_VALE
I was handed a corporate statement denying the corruption in our city's water fund. But the evidence crawling beneath my name is verified by Treasury cryptography. Four point two million dollars was laundered through Cayman account eighty-eight-two, signed by Mayor Arthur Vance—and authorized by our own executive producer.

MARCUS_CRANE (V.O.)
Pull the main breaker! Cut transmission now!

KATHERINE_VALE
The ledger is public. Don't let them hide i—

> SIGNAL LOST.

> CARD: WNLS-24 has temporarily suspended live broadcasting by order of network management.

> FADE OUT.
