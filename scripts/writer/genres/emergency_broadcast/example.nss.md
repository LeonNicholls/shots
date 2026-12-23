Title: REMAIN CALM
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: emergency_broadcast
Global Style: Cinematic

/\*== CAST ==
@GRACE
dna: 40-something female news anchor, coral blazer over black shell top, immaculate broadcast polish over visible exhaustion, steady dark eyes
sex: female
age: 40s
voice: voices/GRACE.wav
wardrobe_default: coral blazer, black shell top, small gold earrings, clear earpiece
engine: Believes the desk is a public trust — the last person in the chain who can still choose the sentence
tics: Squares her script pages against the desk between segments, touches the earpiece with one finger when receiving
mask_crack: On-air smile holds while her eyes stop tracking the teleprompter and fix on the monitor instead
gait: Anchored — she owns the desk; off-air her shoulders drop an inch
business_default: Squaring pages, checking the monitor wall in glances
softening_target: Practiced reassurance cadence, "we'll stay with this for you"
voice_profile: Warm, measured broadcast alto on-air; flatter, faster, lower off-air

@DENNIS
presence: voice_only
sex: male
age: 50s
voice: voices/DENNIS.wav
engine: Protects the station by obeying whoever called last
voice_profile: Compressed earpiece murmur, clipped producer shorthand, stress leaking through pace not volume
audio_bed:
claimed: none
actual: control-room bed — cooling fans, multi-monitor chatter, a second phone ringing unanswered

== PROPS ==
$SCRIPT_PAGES: white script pages, large print, red OFFICIAL ADVISORY header stamp
  role: solving_clue
  placement: surface({desk}, glass_top)
$DESK_TABLET: sleek desk tablet showing the rundown, one item flagged red
placement: surface({desk}, glass_top)
$EARPIECE: clear coiled earpiece
placement: held(@GRACE)

== ZONES ==
{desk}
posture: seated
furniture: glass anchor desk, KLW-9 facia, tablet and script pages
facing: south
wall: north

{monitor_wall}
posture: standing
furniture: floor-to-ceiling monitor wall showing live feeds
facing: south
wall: north
role: backdrop

{studio_floor}
posture: standing
furniture: dark studio floor, taped marks, cable runs, dormant second camera
facing: north
wall: south

== SETS ==
#KLW_STUDIO
slug: INT. KLW-9 STREAMING NEWS STUDIO - NIGHT
set_id: klw_studio
desc: compact vertical-first news studio at night, glowing glass desk, monitor wall alive with feeds, dark floor beyond the light pool
size_m: [8, 7, 4]
zones: {desk}, {monitor_wall}, {studio_floor}
walls:
north: monitor wall
south: dark studio floor and camera position
east: lighting rig wall, dimmed
west: control room window, blinds down, one slat bent
lighting:
key: broadcast_key_neutral 5000K
fill: monitor_wall_spill 6500K
contrast: 4:1
palette: coral, glass blue, alert red
film: digital broadcast clean

== CAMERAS ==
%STUDIO_A
mount: wall(south, {studio_floor}), height_m: 1.6
lens: 35mm portrait, tilt: 0
mode: broadcast_clean
degradation: none, 4K, 30fps
osd: none — graphics composited separately

%FEED_RIDGE
mount: remote, height_m: 12.0
lens: traffic_cam_wide, tilt: -35
mode: color_lowlight
degradation: 720p, 10fps, h264_macroblocking, encode_stutter
osd: "RIDGELINE PKWY DOT-114 | %H:%M"

%FEED_PHONE
mount: remote_handheld, height_m: 1.5
lens: phone_wide portrait, tilt: variable
mode: color_night_phone
degradation: 1080p, 24fps, sensor_noise, stabilizer_warp
osd: none

== GRAPHICS ==
^BUG
kind: bug
position: top_left
style: KLW-9 LIVE, red dot, local clock

^TICKER
kind: ticker
position: bottom_crawl
style: white on alert red, all caps

^LOWER_THIRD
kind: lower_third
position: lower_band
style: coral band, white name line, gray title line

^PIP_FEED
kind: pip
position: upper_frame
style: thin white border, source label
==\*/

#KLW_STUDIO

The monitor wall glows against the dark. One camera light, red.

> > the_bulletin | part: 1 | on_air: true | cam: %STUDIO_A | gfx: ^BUG, ^LOWER_THIRD("Grace Okafor — KLW-9 Live Desk"), ^TICKER("UTILITY INCIDENT AT RIDGELINE RESERVOIR — CREWS ON SCENE — NO PUBLIC RISK")
> > blocking:

    @GRACE: {desk} seated, addressing_lens

@GRACE squares her $SCRIPT_PAGES, finds the lens.

GRACE
Good evening. Authorities are calling tonight's activity at Ridgeline Reservoir a planned utility response. There is, and I'm quoting, no public risk.

> > the_first_feed | part: 1 | on_air: true | cam: %FEED_RIDGE | gfx: ^BUG, ^PIP_FEED(%FEED_RIDGE), ^TICKER("UTILITY INCIDENT AT RIDGELINE RESERVOIR — NO PUBLIC RISK")
> > blocking:

    (empty)

The traffic cam: a column of utility trucks and dark SUVs on Ridgeline Parkway. All of them driving AWAY from the reservoir.

> > the_earpiece | part: 1 | on_air: false | cam: %STUDIO_A | gfx: none
> > blocking:

    @GRACE: {desk} seated, touching_earpiece

Off-air. Her shoulders drop an inch.

DENNIS (V.O.)
(earpiece)
Great read. Stay on the advisory language. Nothing about the convoy.

GRACE
Dennis, the convoy is leaving. Who ordered the—

DENNIS (V.O.)
Back in five, four—

> > the_divergence | part: 2 | on_air: true | cam: %STUDIO_A | gfx: ^BUG, ^LOWER_THIRD("Grace Okafor — KLW-9 Live Desk"), ^TICKER("OFFICIALS: NO EVACUATION ORDERED — AVOID RIDGELINE PKWY")
> > blocking:

    @GRACE: {desk} seated, addressing_lens

GRACE
We're getting viewer video from the Ridgeline area now—

> > the_viewer_video | part: 2 | on_air: true | cam: %FEED_PHONE | gfx: ^BUG, ^PIP_FEED(%FEED_PHONE), ^TICKER("OFFICIALS: NO EVACUATION ORDERED — AVOID RIDGELINE PKWY")
> > blocking:

    (empty)

Handheld phone video: a residential street. Every porch light on. Families loading cars in the dark. A figure in a reflective vest waves the camera off —

> SIGNAL LOST.

> > the_non_answer | part: 2 | on_air: false | cam: %STUDIO_A | gfx: none
> > blocking:

    @GRACE: {desk} seated, confronting_earpiece

GRACE
(fast, low)
The ticker says no evacuation. That street IS evacuating. Which one am I reading?

DENNIS (V.O.)
The one on the desk. New pages coming.

The control-room bed behind his voice: a second phone, ringing and ringing.

> > the_script | part: 3 | on_air: false | cam: %STUDIO_A | gfx: none
> > blocking:

    @GRACE: {desk} seated, reading_pages

Insert: the $SCRIPT_PAGES — red OFFICIAL ADVISORY stamp: "RESIDENTS SHOULD REMAIN IN THEIR HOMES. ROADS MUST STAY CLEAR FOR RESPONSE VEHICLES."

Behind her, on the {monitor_wall}: %FEED_RIDGE — the response vehicles, still streaming the other way.

GRACE
(quiet)
Remain in their homes.

DENNIS (V.O.)
Word for word, Grace. That's from upstairs. Live in three.

> > the_read | part: 3 | on_air: true | cam: %STUDIO_A | gfx: ^BUG, ^LOWER_THIRD("OFFICIAL ADVISORY"), ^TICKER("ADVISORY: REMAIN IN YOUR HOMES — KEEP ROADS CLEAR")
> > blocking:

    @GRACE: {desk} seated, addressing_lens

@GRACE holds the pages. Broadcast smile. Her eyes stop tracking the prompter and fix on the monitor wall.

GRACE
Officials are now asking residents to remain in their homes, so that roads stay clear for... for response vehicles, which...

She stops. The word hangs.

> > off_script | part: 4 | on_air: true | cam: %STUDIO_A | gfx: ^BUG, ^TICKER("ADVISORY: REMAIN IN YOUR HOMES — KEEP ROADS CLEAR")
> > blocking:

    @GRACE: {desk} seated, addressing_lens

@GRACE sets the $SCRIPT_PAGES down. Squares them once. Looks into the lens.

GRACE
I've been handed language that says remain calm and remain home. You can see the same feed I can. The response vehicles are leaving. The people who wrote this page are leaving. Whatever this is — don't wait for us to name it. Go n—

> SIGNAL LOST.

> CARD: KLW-9 has temporarily suspended live programming. Please stand by for official information.

> FADE OUT.
