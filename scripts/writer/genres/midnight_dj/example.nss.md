Title: FREQUENCY ONE-OH-FOUR
Author: Screenwriter John
Draft date: 2026-09-01
Format: NoosphereScreenplay v0.2
Genre: midnight_dj
Global Style: Cinematic

/*== CAST ==
@DJ_MARCUS
  dna: 40-something male night radio host, heavy charcoal cable-knit sweater, dark stubble, tired empathetic hazel eyes, oversized studio broadcast headphones around his neck
  sex: male
  age: 40s
  voice: voices/DJ_MARCUS.wav
  wardrobe_default: charcoal wool sweater, dark corduroys, silver wedding band
  engine: Provides a steady human voice in the dark for insomnia listeners, prideful of his local geography
  tics: Slides audio fader up and down with thumb and forefinger, leans within two inches of condenser mic
  mask_crack: Breath audibly catches in the condenser mic and hand freezes on fader when caller names the transmitter road
  gait: Stationary — seated at broadcast console
  business_default: Adjusting microphone boom, cueing vinyl records, glancing at studio storm radar
  softening_target: Deep, warm, late-night FM cadence ("Stay with me out there on the wet roads")
  voice_profile: Intimate, velvety, midnight radio baritone

@CALLER_DEVON
  presence: voice_only
  sex: male
  age: 30s
  voice: voices/CALLER_DEVON.wav
  engine: Panicked driver stranded in severe weather seeking reassurance from a familiar voice
  tics: Sharp gasps between sentences, windshield wiper rhythmic slap in background
  mask_crack: Vocal cadence shifts from fear to cold calculated calm when tower coordinates are confirmed
  voice_profile: Shivering, high-strung tenor over cellular connection with road noise
  audio_bed:
    claimed: Route 9 mountain pass fifteen miles north — heavy rain on windshield, rhythmic wiper slap, distant thunder
    actual: Transmitter access road directly outside the studio — exact 120Hz station generator hum and rain against glass

== GRAPHICS ==
^ON_AIR_BANNER
  kind: alert_banner
  position: top
  style: glowing crimson neon, white lettering

^STATION_BUG
  kind: bug
  position: bottom_right
  style: WKST 104.7 FM — MIDNIGHT VOICES

^CALLER_ID
  kind: lower_third
  position: lower_band
  style: LINE 2: DEVON (ROUTE 9)

== MOTIFS ==
&HIGHWAY_RAIN
  dna: torrential rain washing over black asphalt under sweep of amber halogen headlights

== PROPS ==
$BROADCAST_MIC: large studio condenser microphone on flexible steel articulated boom arm with round black foam pop filter
  placement: surface({dj_console}, mic_boom)
$PHONE_HYBRID_CONSOLE: broadcast telephone hybrid console with illuminated buttons for LINE 1 through LINE 4
  role: solving_clue
  placement: surface({dj_console}, desktop)
$RAIN_RADAR_SCREEN: CRT weather display showing rotating Doppler radar sweep with severe red storm cell over ridge
  placement: surface({dj_console}, desktop)

== ZONES ==
{dj_console}
  posture: seated
  furniture: curved acoustic broadcast desk with mixer faders, mic boom, and phone hybrid
  facing: south
  wall: north

== SETS ==
#RADIO_STUDIO_BOOTH
  slug: INT. WKST RADIO BOOTH - NIGHT
  set_id: convenience_store
  desc: dim soundproof radio studio with dark acoustic foam panels, red ON AIR sign, and rain-streaked exterior window
  size_m: [4.0, 4.5, 2.8]
  zones: {dj_console}
  walls:
    north: acoustic foam wall with studio equipment rack and radar monitor
    south: soundproof glass window looking into empty control room
    east:  studio wall with glowing illuminated red ON AIR sign
    west:  rain-streaked double-pane window facing broadcast tower
  lighting:
    key:      on_air_neon_red 2200K
    fill:     desk_lamp_amber 3000K
    contrast: 5:1
    palette:  neon red, warm amber, charcoal grey, rain slate
    film:     Kodak Vision3 500T
==*/

#RADIO_STUDIO_BOOTH

The red glow of ^ON_AIR_BANNER washes over the console. Rain drums steadily against the studio glass.

>> the_graveyard_shift | part: 1 | on_air: true | gfx: ^STATION_BUG, ^ON_AIR_BANNER | axis: DJ_MARCUS<->$BROADCAST_MIC | a_side: east
  blocking:
    @DJ_MARCUS: {dj_console} seated, adjusting_fader

@DJ_MARCUS pulls the $BROADCAST_MIC close, resting his thumb on the fader.

DJ_MARCUS
It's 2:14 AM on WKST 104.7. The storm is sitting right over Blackwood Ridge. We have Devon on Line 2. You're on the air, Devon.

A burst of phone static and rhythmic wiper slap fills the broadcast.

CALLER_DEVON (V.O.)
Marcus? Marcus, thank God you're still broadcasting. I'm stuck on Route 9. The power lines came down across both lanes.

INSERT: the $PHONE_HYBRID_CONSOLE — Line 2 button pulses bright green beside the audio meter.

>> the_roadside_anomaly | part: 2 | on_air: true | gfx: ^STATION_BUG, ^CALLER_ID | axis: DJ_MARCUS<->$BROADCAST_MIC | a_side: east
  blocking:
    @DJ_MARCUS: {dj_console} seated, glancing_at_radar

@DJ_MARCUS glances at the $RAIN_RADAR_SCREEN.

DJ_MARCUS
Stay in the vehicle, Devon. State patrol is rolling trucks from the county line. How far north of the bridge are you?

CALLER_DEVON (V.O.)
That's just it, Marcus. There's a black sedan parked twenty feet ahead of me. Its hazard lights are off, but the driver's door is standing wide open in the rain.

>> the_highway_cutaway | part: 2 | mode: montage
>> shots:
    - &HIGHWAY_RAIN washing over black asphalt under the slow sweep of halogen headlights
    - an empty car door swinging in the gale beside flooded drainage ditches

>> the_studio_proximity | part: 3 | on_air: false | gfx: none | axis: DJ_MARCUS<->$BROADCAST_MIC | a_side: east
  blocking:
    @DJ_MARCUS: {dj_console} seated, muting_mic

@DJ_MARCUS slaps the red mute button down. The ^ON_AIR_BANNER dims.

He leans over the console. Behind @CALLER_DEVON's voice on the private monitor, a heavy 120Hz diesel generator hum rattles the audio.

DJ_MARCUS
Route 9 doesn't have industrial generators. Only our transmitter does.

A violent crack of lightning explodes directly over the studio roof.

At the exact same millisecond, the lightning crash rips through @CALLER_DEVON's phone line without delay.

>> the_final_transmission | part: 4 | on_air: true | gfx: ^STATION_BUG, ^ON_AIR_BANNER | axis: DJ_MARCUS<->$BROADCAST_MIC | a_side: east
  blocking:
    @DJ_MARCUS: {dj_console} seated, looking_at_window

@DJ_MARCUS hits the live fader back up.

DJ_MARCUS
Devon... you're not on Route 9.

CALLER_DEVON (V.O.)
No, Marcus. I'm standing in the gravel lot outside your soundproof booth. Look through the blinds.

@DJ_MARCUS turns slowly toward the rain-streaked window.

Outside in the dark, twin halogen headlights flash twice through the wet glass.

> FADE OUT.
