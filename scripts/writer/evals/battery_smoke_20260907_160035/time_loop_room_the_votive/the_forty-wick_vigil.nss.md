Title: THE FORTY-WICK VIGIL
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: time_loop_room
Global Style: Cinematic

/*== CAST ==
@ELENA
dna: Slender, sharp-featured woman in her mid-30s with hollow exhaustion beneath dark amber eyes, pale winter-chapped lips, and dark auburn hair hastily pinned into a fraying knot; wears a damp charcoal wool traveling coat over an oatmeal cable-knit turtleneck and salt-spattered corduroy trousers.
presence: on_camera
sex: female
age: 30s
voice: Low-register alto strained by cold mountain air and repressed tremors, speaking in clipped, analytical self-talk that fractures into ragged whispers during panic resets..wav
wardrobe_default: Heavy charcoal wool overcoat over an oatmeal cable-knit turtleneck sweater, dark slate corduroy trousers, and distressed leather traveling boots.
engine: Desperation to outrun the crushing guilt of an unanswered call, masking unbearable grief behind compulsive physical problem-solving.
tics: Presses thumb knuckle into her sternum when fighting off sleep; Repeatedly counts physical objects in sets of four under her breath; Scratches the dry wax buildup on her thumbnail when cornered
mask_crack: A sharp, involuntary intake of breath followed by an unsteady jaw tremor whenever her eyes touch the red wax seal on the writing desk.
gait: Rigid, forward-leaning strides on the balls of her feet, pacing the tight 4-meter room perimeter with tense, cornered-animal pivots.
business_default: Testing physical resistance of fixtures—running fingertips over cold brass, pulling iron latches, measuring candle wick height against index knuckle
softening_target: A silver-framed locket worn beneath her collar that she clutches only when she believes she is about to freeze or reset.
voice_profile: Rapid, hushed cadence transitioning from brisk clinical deduction to ragged, hyperventilating whispers during panic resets.

== PROPS ==
$ALTAR_CANDLE: A 15cm tapered natural beeswax altar candle held in an ornate heavy brass saucer with a finger loop; pooling golden wax forms concentric ridged tiers around a glowing cotton wick.
  persists: true
  placement: surface({nightstand_zone}, center)
  state(1): Tall 14.5cm golden beeswax pillar in brass saucer; pristine smooth surface with first pool of molten wax forming around a steady 1cm flame.
  state(2): Burned down to 10.2cm; outer rim scarred by 10 distinct guttered wax tiers from prior resets; wax pool widening toward brass edge.
  state(3): Reduced to a 3.8cm stub; wick tilted and curling, struggling above a deep molten pool; 35 tally marks etched into the brass saucer edge.
  state(4): Final 0.8cm wax disc; wick trimmed to ember-thin tip; molten pool drains and cools into a solid translucent disc as dawn light hits.

$SEALED_LETTER: A thick cream linen envelope addressed to 'Elena' in trembling black fountain pen ink, sealed with an intact crimson church-parish wax stamp.
  placement: surface({writing_desk_zone}, center)

$FOUNTAIN_PEN: A heavy black lacquer fountain pen with a tarnished gold nib, laid horizontally parallel to the writing blotter.
  placement: surface({writing_desk_zone}, right)

$IRON_MANTEL_CLOCK: A heavy black cast-iron gothic mantel clock with an ornate filigree face, roman numerals, and a stationary brass second hand.
  placement: surface({mantelpiece_zone}, center)

$WOOL_BED_BLANKET: A coarse, crimson wool parish blanket with fraying black stitching along the hem, folded across the foot of the iron bedstead.
  placement: surface({bed_zone}, foot)

$BRASS_KEY: A heavy 4-inch mortise skeleton key made of tarnished solid brass, sitting on a round pewter dish near the door.
  placement: surface({key_dish_zone}, center)

== ZONES ==
{bed_zone}
posture: lying
furniture: iron frame single bedstead with coarse ticking mattress
facing: east
wall: west
role: wake_anchor

{nightstand_zone}
posture: standing
furniture: small mahogany single-drawer nightstand
facing: east
wall: west
role: persistent_prop_surface

{writing_desk_zone}
posture: seated
furniture: heavy oak library desk with leather blotter and straight-backed chair
facing: north
wall: north
role: break_condition_station

{arched_window_zone}
posture: standing
furniture: stone window sill beneath lancet window
facing: north
wall: north
role: exterior_blizzard_view

{mantelpiece_zone}
posture: standing
furniture: timber fireplace mantelpiece
facing: west
wall: east
role: temporal_anchor_surface

{heavy_door_zone}
posture: standing
furniture: heavy oak plank door with iron mortise latch
facing: south
wall: south
role: false_exit

{key_dish_zone}
posture: standing
furniture: pewter dish on wooden corner pedestal
facing: south
wall: south
role: prop_holding

== SETS ==
#RECTORY_GUEST_ROOM
slug: INT. RECTORY GUEST ROOM - NIGHT
set_id: rectory_guest_room
desc: A sparse, high-ceilinged 19th-century parish rectory guest room with rough whitewashed lime plaster walls, exposed dark timber ceiling beams, a single gothic lancet window battered by a raging snow blizzard, an iron bedstead with wool linens, a heavy oak writing desk with a leather blotter, and a cold stone hearth with an iron mantel.
size_m: [4.5, 4.0, 3.2]
zones: {bed_zone}, {nightstand_zone}, {writing_desk_zone}, {arched_window_zone}, {mantelpiece_zone}, {heavy_door_zone}, {key_dish_zone}
walls:
  north: Rough whitewashed plaster with a 2.2m tall gothic lancet arched window in carved limestone frame; blizzard snow battering the outside panes.
  south: Dark rough stone with a heavy plank oak door, iron strap hinges, slide bolt, and a small carved wooden corner shelf.
  east: Chiseled fieldstone fireplace chimney breast with a cold soot hearth, iron grate, and heavy timber mantel shelf holding the gothic clock.
  west: Whitewashed lime plaster wall with a low iron frame single bedstead, mahogany nightstand, and brass wall sconce.
lighting:
  key: Warm golden directional flame light from $ALTAR_CANDLE at 2200K casting long flickering shadows along plaster walls
  fill: Deep icy cyan moonlight and blizzard scatter diffusing through lancet window at 6500K
  contrast: 8:1
  palette: ['#1A1612', '#D4AF37', '#4A6B82', '#8C2D19', '#E8E2D2']
  film: Fujifilm Superia 400

== LOOP ==
trigger: falling asleep (eyes closing in surrender or exhaustion)
reset_state:
  $ALTAR_CANDLE: surface({nightstand_zone}, center) [EXEMPT: retains cumulative burn height and guttered wax tiers]
  $BRASS_KEY: surface({key_dish_zone}, center), sitting on pewter dish
  $FOUNTAIN_PEN: surface({writing_desk_zone}, right), capped on leather blotter
  $IRON_MANTEL_CLOCK: surface({mantelpiece_zone}, center), hands fixed at 11:42 PM
  $SEALED_LETTER: surface({writing_desk_zone}, center), crimson wax seal intact
  $WOOL_BED_BLANKET: surface({bed_zone}, foot), folded in hospital corners
  @ELENA: {bed_zone} lying supine on iron bedstead, waking with a violent gasp and right hand gripping mattress edge
persists: $ALTAR_CANDLE
anchors: Three-pronged frost crystal pattern on lower-left pane of arched lancet window, Cast iron mantel clock hands pinned precisely at 11:42 PM, Taut hospital corner folds of crimson wool blanket across iron bed foot, Pristine unbroken circular impression on the red wax seal of $SEALED_LETTER

==*/

#RECTORY_GUEST_ROOM

Blizzard wind howls against the lancet glass. The flame of the $ALTAR_CANDLE flickers. The $IRON_MANTEL_CLOCK sits frozen at 11:42.

>> wake_first | part: 1 | loop: 1 | axis: ELENA<->{arched_window_zone} | a_side: east
  blocking:
    @ELENA: {bed_zone} lying, waking

@ELENA gasps awake on the {bed_zone}, shivering under the $WOOL_BED_BLANKET as blizzard snow batters the lancet window.

ELENA
(whispering)
One, two, three, four. Just shelter.

>> avoid_letter | part: 1 | loop: 1 | axis: ELENA<->{writing_desk_zone} | a_side: north
  blocking:
    @ELENA: {bed_zone} -> {arched_window_zone} standing, pacing

@ELENA paces to the {arched_window_zone}, avoiding the {writing_desk_zone} where the $SEALED_LETTER sits with its intact crimson wax seal.

ELENA
I will not read it. I just need sleep.

>> sleep_trigger | part: 1 | loop: 1 | axis: ELENA<->{nightstand_zone} | a_side: west
  blocking:
    @ELENA: {arched_window_zone} -> {bed_zone} lying, collapsing

@ELENA collapses onto the {bed_zone}, pulling the blanket up and shutting her eyes.

> RESET.

>> wake_deja_vu | part: 1 | loop: 2 | axis: ELENA<->$IRON_MANTEL_CLOCK | a_side: east
  blocking:
    @ELENA: {bed_zone} lying, waking

@ELENA snaps awake on the {bed_zone} with the exact same violent gasp.

INSERT SHOT: The $IRON_MANTEL_CLOCK on the {mantelpiece_zone}—frozen at 11:42.

CLOSE ON: The $ALTAR_CANDLE on the {nightstand_zone}—visibly shorter, flame guttering over a puddle of molten wax.

ELENA
Eleven forty-two... But the candle burned down.

>> test_reset | part: 2 | loop: 2 | axis: ELENA<->{writing_desk_zone} | a_side: north
  blocking:
    @ELENA: {bed_zone} -> {writing_desk_zone} seated, testing

@ELENA crosses to the {writing_desk_zone} and sits in the straight-backed chair. She uncaps the $FOUNTAIN_PEN on the blotter.

ELENA
If this is a dream, it resets when I sleep. Prove it.

>> audit_candle | part: 2 | loop: 2 | axis: ELENA<->{nightstand_zone} | a_side: west
  blocking:
    @ELENA: {writing_desk_zone} -> {nightstand_zone} standing, auditing

@ELENA stands and crosses to the {nightstand_zone}, inspecting the $ALTAR_CANDLE.

INSERT SHOT: ECU on the $ALTAR_CANDLE stem—ten hardened wax ridges cascade down the 10.2cm column.

ELENA
Ten ridges... ten resets while I slept. A third of a centimeter per loop. This candle is a fuse.

>> the_calculation | part: 2 | loop: 2 | axis: ELENA<->{mantelpiece_zone} | a_side: east
  blocking:
    @ELENA: {nightstand_zone} -> {mantelpiece_zone} standing, horrified

@ELENA backs toward {mantelpiece_zone}, staring in terror between the frozen clock and the melting flame.

ELENA
Fifteen centimeters total. Forty resets maximum before the wick drowns.

>> sleep_test | part: 2 | loop: 2 | axis: ELENA<->{bed_zone} | a_side: west
  blocking:
    @ELENA: {mantelpiece_zone} -> {bed_zone} lying, testing

@ELENA moves to the {bed_zone} and lies down, forcing her eyes shut to trigger the reset.

> RESET.

>> wake_loop_three | part: 3 | loop: 3 | axis: ELENA<->{key_dish_zone} | a_side: east
  blocking:
    @ELENA: {bed_zone} lying, waking

@ELENA gasps awake on the {bed_zone}. At the {writing_desk_zone}, the $FOUNTAIN_PEN sits capped once more.

>> seize_key | part: 3 | loop: 3 | axis: ELENA<->{key_dish_zone} | a_side: south
  blocking:
    @ELENA: {bed_zone} -> {key_dish_zone} standing, rushing

@ELENA rushes to the {key_dish_zone} and grabs the heavy $BRASS_KEY from the pewter dish.

ELENA
I will not stay here to burn out.

>> blizzard_escape | part: 3 | loop: 3 | axis: ELENA<->{heavy_door_zone} | a_side: south
  blocking:
    @ELENA: {key_dish_zone} -> {heavy_door_zone} standing, unlocking

She unlocks the {heavy_door_zone} with the key and plunges into the howling blizzard hallway.

Sub-zero shock freezes her breath, knocking her unconscious.

> RESET.

>> the_tallies | part: 3 | loop: 4 | axis: ELENA<->{nightstand_zone} | a_side: west
  blocking:
    @ELENA: {bed_zone} -> {nightstand_zone} standing, inspecting

@ELENA awakens on the {bed_zone}, shivering violently. She scrambles to the {nightstand_zone} and lifts the $ALTAR_CANDLE.

INSERT SHOT: ECU on the brass saucer—thirty-five tally notches carved into the thick wax crust with the key point. The $ALTAR_CANDLE is a 3.8cm stub drowning in melted wax.

ELENA
(ragged whisper)
Thirty-five tallies... thirty-five loops wasted. The wick is drowning. Almost no fuel left.

>> the_realization | part: 3 | loop: 4 | axis: ELENA<->{writing_desk_zone} | a_side: north
  blocking:
    @ELENA: {nightstand_zone} standing, turning

@ELENA stands at the {nightstand_zone}, looking across at the {writing_desk_zone} where the $SEALED_LETTER waits under the flickering candle.

ELENA
The door is a trap. The only exit is the truth.

>> break_the_seal | part: 4 | loop: 4 | axis: ELENA<->{writing_desk_zone} | a_side: north
  blocking:
    @ELENA: {nightstand_zone} -> {writing_desk_zone} seated, breaking_seal

@ELENA crosses to the {writing_desk_zone} and sits in the straight-backed chair. She lifts the $SEALED_LETTER and breaks the crimson wax seal.

ELENA
(voice cracking)
Elena... forgive yourself for not answering. I never blamed you. Let me go.

>> the_stillness | part: 4 | loop: 4 | axis: ELENA<->$IRON_MANTEL_CLOCK | a_side: east
  blocking:
    @ELENA: {writing_desk_zone} seated, holding_still

@ELENA holds the letter to her heart, keeping her eyes wide. She stares at the $IRON_MANTEL_CLOCK on the {mantelpiece_zone}.

The drowning wick of the $ALTAR_CANDLE steadies into a calm flame.

INSERT SHOT: The $IRON_MANTEL_CLOCK face. The second hand snaps forward with a mechanical CLACK. The minute hand clicks to 11:43.

Outside, the blizzard calms. Peaceful moonlight streams through the lancet window at {arched_window_zone}, illuminating the room.

@ELENA exhales a sob of relief and smiles through her tears.

> FADE OUT.
