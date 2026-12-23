Title: THE ZERO-DELAY TRANSMISSION
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: midnight_dj
Global Style: Cinematic

/*== CAST ==
@LEO_VANCE
dna: Weathered 52-year-old radio veteran with silver-streaked dark hair pushed back, deep laugh lines around tired eyes, heavy stubble along a sharp jawline, wearing tortoiseshell glasses and a slouchy posture behind the console.
render_fidelity: high_res_close
presence: on_camera
sex: male
age: 50s
voice: Deep, resonant baritone with a smooth late-night cadence and slight gravel.wav
wardrobe_default: Washed charcoal denim shirt over a faded black band t-shirt, loose olive corduroy trousers, and heavy brown leather boots.
engine: Desperation to maintain on-air vocal control and calm authority while private terror mounts.
tics: Rhythmically tapping index finger on the master fader knob; Tugging right earphone off his ear to compare raw room sound with headphone feed; Rapidly adjusting glasses bridge with thumb
mask_crack: A sudden stammer in his smooth radio voice followed by a sharp intake of breath as his hand trembles over the mute button.
gait: Slow, deliberate slouching lean over the mixing console; shifts into rigid, defensive paralysis.
business_default: Riding the gain fader on the mixer with right fingertips while cradling studio headphones with left hand
softening_target: A worn silver wedding ring he continuously twists when anxious on air.
voice_profile: Intimate, velvety FM-radio baritone; transitions under pressure into a sharp, breathy staccato cadence.

@CALLER_DAVID
presence: voice_only
voice: Soft, flat midwestern tenor with chillingly polite, measured pacing.wav
voice_profile: Flat, soft-spoken tenor with a clinical, unhurried cadence and subtle rhythmic pauses.
engine: To force the host into a terrifying realization of intimate physical proximity without raising his voice.
audio_bed:
  actual: Station HVAC compressor drone, zero-delay studio monitor bleed, subtle carpet floorboard creak
  claimed: Wipers slapping against windshield, heavy rain drumming on car roof, distant highway rumble

== PROPS ==
$BROADCAST_MIC: Professional matte black Shure SM7B broadcast microphone with cylindrical foam windscreen on an adjustable scissor boom arm.
  placement: surface({mic_stand_zone}, center)

$AUDIO_MIXER: 12-channel radio broadcast mixing console with linear motorized faders, illuminated red mute buttons, and dual analog needle VU meters.
  placement: surface({dj_console_zone}, center)

$STUDIO_HEADPHONES: Over-ear professional studio monitor headphones with thick padded headband and coiled black cable plugged into console jack.
  placement: held(@LEO_VANCE)
  role: solving_clue
  clue: true

$ON_AIR_SIGN: Rectangular brushed aluminum light box mounted above the soundproof door with glowing cherry-red neon acrylic lettering: ON AIR.
  placement: surface({studio_door_zone}, wall_mount)

$ROTARY_PHONE_HYBRID: Broadcast telco phone hybrid unit with illuminated flashing line buttons and caller-hold toggle switches.
  placement: surface({dj_console_zone}, left)

$RADAR_MONITOR: Flickering CRT weather radar terminal displaying green-and-yellow Doppler precipitation bands across the county map.
  placement: surface({equipment_rack_zone}, top_shelf)

$COFFEE_MUG: Heavy white ceramic diner coffee mug with WKLY 94.7 FM logo in faded navy print.
  placement: surface({dj_console_zone}, right)

$NOTEPAD: Yellow legal notepad with handwritten call logs and station ad copy scribbled in blue ink.
  placement: surface({dj_console_zone}, center_right)

$PEN: Brushed metal ballpoint pen with click mechanism.
  placement: held(@LEO_VANCE)

== ZONES ==
{dj_console_zone}
posture: seated
furniture: Ergonomic leather swivel task chair at curved melamine broadcast desk with recessed 12-channel audio mixer
facing: south
wall: south
role: primary_broadcast

{mic_stand_zone}
posture: seated
furniture: Heavy articulating spring-loaded boom arm holding broadcast microphone with foam pop filter
facing: south
wall: south
role: microphone_mount

{equipment_rack_zone}
posture: standing
furniture: 19-inch steel audio equipment server rack with blinking modular limiter/compressor units and CRT radar
facing: west
wall: east
role: auxiliary_gear

{studio_door_zone}
posture: standing
furniture: Heavy sound-lock acoustic door with drop-down rubber seal and wire-mesh viewing portal
facing: north
wall: north
role: entrance_exit

{blinds_window_zone}
posture: standing
furniture: Venetian aluminum window blinds overlooking the rain-lashed transmission mast yard
facing: south
wall: south
role: observation

== SETS ==
#RADIO_BROADCAST_BOOTH
slug: INT. RADIO BROADCAST BOOTH - NIGHT
set_id: radio_broadcast_booth
desc: Soundproof midnight radio broadcast booth with dark charcoal acoustic wedge foam, curved melamine control console, glowing red ON AIR sign over the sound-lock door, and rain-lashed double-pane glass overlooking the pulsing red transmitter mast.
size_m: [4.5, 4.0, 2.8]
zones: {dj_console_zone}, {mic_stand_zone}, {equipment_rack_zone}, {studio_door_zone}, {blinds_window_zone}
walls:
  north: Acoustic foam wedge panels with wall-mounted glowing ON AIR sign and soundproof exit door with glass portal
  south: Double-pane acoustic studio glass with rain streaking down and view of pulsing red transmission mast through blinds
  east: Acoustic diffuser wood slat wall with 19-inch equipment rack and CRT radar terminal
  west: Fabric-wrapped acoustic panels with vintage vinyl record shelves and a silent sweep wall clock
lighting:
  key: Warm tungsten 3200K desk gooseneck lamp illuminating mixing board and host face
  fill: Diffused cool cyan 5600K bounce off acoustic foam
  contrast: 4:1
  palette: Midnight navy, tungsten amber, cherry neon red, muted storm gray
  film: Fujifilm Superia 400

== CAMERAS ==
%CAM_01_CONSOLE
mount: tripod(south, {dj_console_zone}), height_m: 1.3
lens: 35mm prime, f/1.8 shallow depth of field
mode: color_lowlight
degradation: clean filmic 4k, subtle anamorphic streak

%CAM_02_MIC_ECU
mount: articulating_arm(east, {mic_stand_zone}), height_m: 1.2
lens: 85mm macro, tilt: -10
mode: color_lowlight
degradation: macro detail, high-contrast bokeh reflections

%CAM_03_DOOR_WIDE
mount: wall(south_corner, {studio_door_zone}), height_m: 2.2
lens: 24mm wide, tilt: -20
mode: color_lowlight
degradation: deep shadow chiaroscuro, red neon spill

== GRAPHICS ==
^ON_AIR_BANNER
kind: bug
position: top_left
style: Solid crimson red badge with glowing white sans-serif text [● LIVE ON AIR - WKLY 94.7 FM]

^CALLER_ID
kind: lower_third
position: lower_third
style: Translucent dark glass lower-third with cyan monospace text [LINE 1: DAVID - ROUTE 9 / PINE RIDGE]

^STATION_BUG
kind: bug
position: top_left
style: Small glowing amber station logo in top corner reading [94.7 THE NIGHT WIRE]

== MOTIFS ==
&HIGHWAY_RAIN
dna: Cinematic vertical b-roll cuts of blinding torrential rain sweeping across black asphalt and streaking across neon transmission tower beacons.

&PULSING_TOWER_BEACON
dna: The rhythmic, hypnotic ruby-red pulse of the station transmitter beacon cutting through rain-streaked window blinds.

==*/

#RADIO_BROADCAST_BOOTH

#RADIO_BROADCAST_BOOTH

A deluge of rain lashes the soundproof glass. The cherry-red $ON_AIR_SIGN bathes the booth in crimson light.

>> the_graveyard_shift | part: 1 | on_air: true | cam: %CAM_01_CONSOLE | gfx: ^STATION_BUG, ^ON_AIR_BANNER, ^CALLER_ID | axis: LEO_VANCE<->$BROADCAST_MIC | a_side: east
  blocking:
    @LEO_VANCE: {dj_console_zone} seated, adjusting_fader

@LEO_VANCE leans into the {dj_console_zone}, riding the fader on the $AUDIO_MIXER. He pulls the $BROADCAST_MIC forward on its boom at the {mic_stand_zone}.

LEO_VANCE
Two-fourteen on WKLY 94.7, The Night Wire. We're high on Black Mountain while a squall pummels the county. Line one, you're on the air.

CALLER_DAVID (V.O.)
Leo? Thank God. I'm stalled on Route 9 near Pine Ridge. The rain is blinding. My wipers can't keep up.

INSERT: the $ROTARY_PHONE_HYBRID — Line 1 pulses cyan beside the audio level needle.

A colossal crack of lightning detonates outside.

Through his $STUDIO_HEADPHONES, the thunder hits @CALLER_DAVID's phone at the exact microsecond the studio ceiling shudders overhead.

LEO_VANCE
David... did that lightning strike right beside your car?

CALLER_DAVID (V.O.)
Right above me, Leo. Shook my entire frame.

>> the_roadside_anomaly | part: 2 | on_air: true | cam: %CAM_01_CONSOLE | gfx: ^STATION_BUG, ^ON_AIR_BANNER, ^CALLER_ID | axis: LEO_VANCE<->$BROADCAST_MIC | a_side: east
  blocking:
    @LEO_VANCE: {dj_console_zone} seated, checking_radar

@LEO_VANCE presses the right ear-cup of his $STUDIO_HEADPHONES. Behind @CALLER_DAVID's voice, a steady, low-frequency mechanical hum drones through the line.

LEO_VANCE
You say you're forty miles west at Pine Ridge? Highway patrol hasn't reported washouts that far out.

CALLER_DAVID (V.O.)
It came down out of nowhere. I can hear your transmission cutting through the squall.

>> the_highway_cutaway | part: 2 | mode: montage
>> shots:
    - &HIGHWAY_RAIN washing over empty asphalt under the sweep of distant halogen headlights
    - dark pine branches whipping against abandoned telephone poles

>> radar_check | part: 2 | on_air: true | cam: %CAM_02_MIC_ECU | gfx: ^STATION_BUG, ^ON_AIR_BANNER, ^CALLER_ID | axis: LEO_VANCE<->$RADAR_MONITOR | a_side: south
  blocking:
    @LEO_VANCE: {dj_console_zone} seated, leaning_forward

@LEO_VANCE turns toward the {equipment_rack_zone} to inspect the $RADAR_MONITOR. The Doppler screen glows vibrant red directly over Black Mountain, while Pine Ridge is completely clear.

INSERT: the $COFFEE_MUG — ripples form concentric rings across the dark coffee surface as the bass drone vibrates the desk.

LEO_VANCE
David, what's that droning sound behind your voice? It sounds like an industrial compressor.

CALLER_DAVID (V.O.)
Just my heater fan, Leo. Trying to keep warm in the dark.

>> off_air_isolation | part: 3 | on_air: false | cam: %CAM_02_MIC_ECU | gfx: none | axis: LEO_VANCE<->$AUDIO_MIXER | a_side: east
  blocking:
    @LEO_VANCE: {dj_console_zone} seated, pressing_mute

@LEO_VANCE slams the red broadcast mute button on the $AUDIO_MIXER. The ^ON_AIR_BANNER goes dark, leaving the booth in eerie amber desk light.

He clicks his brushed metal $PEN and scribbles a timestamp on the yellow $NOTEPAD.

LEO_VANCE
We're off the air, David. Just you and me on the studio line.

CALLER_DAVID (V.O.)
Why did you cut the music, Leo? I was enjoying the show.

@LEO_VANCE freezes. Through his $STUDIO_HEADPHONES, he hears the acoustic reverberation of his own off-mic voice feeding back through @CALLER_DAVID's phone—with zero millisecond latency.

LEO_VANCE
If you were forty miles out at Pine Ridge, sound takes over three minutes to travel across the valley. And our digital FM transmitter chain has an unavoidable seven-second buffer delay.

CALLER_DAVID (V.O.)
You always had an ear for acoustics, Leo.

LEO_VANCE
There is no delay on your phone. You're hearing my voice straight through the open hallway monitor outside my sound-lock door.

CLOSE ON: the $AUDIO_MIXER — @LEO_VANCE reaches out and pulls the hallway monitor pot to zero.

On @CALLER_DAVID's line, the background vocal echo instantly vanishes into pure dead silence.

>> the_final_transmission | part: 4 | on_air: true | cam: %CAM_03_DOOR_WIDE | gfx: ^STATION_BUG, ^ON_AIR_BANNER, ^CALLER_ID | axis: LEO_VANCE<->$ON_AIR_SIGN | a_side: north
  blocking:
    @LEO_VANCE: {dj_console_zone} seated, staring_at_door

@LEO_VANCE shoves the live broadcast fader on the $AUDIO_MIXER back up. The $ON_AIR_SIGN flashes blinding crimson.

Through the aluminum blinds at the {blinds_window_zone}, &PULSING_TOWER_BEACON cuts through the deluge with a rhythmic ruby pulse.

LEO_VANCE
You never broke down on Route 9.

CALLER_DAVID (V.O.)
I've been in the hallway since midnight, Leo. Thank you for keeping me company.

ECU: the wire-mesh glass portal at the {studio_door_zone}.

Three sharp, physical knocks rap against the glass portal—synchronized perfectly with three metallic clicks over the $ROTARY_PHONE_HYBRID.

Slowly, the heavy brass door handle at the {studio_door_zone} begins to turn.

@LEO_VANCE leans close to the $BROADCAST_MIC with trembling lips.

LEO_VANCE
To everyone listening out there in the dark... this is Leo Vance signing off.

The latch clicks open as cold shadow spills across the floor.

> FADE OUT.
