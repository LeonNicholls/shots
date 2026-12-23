Title: THE PRICE OF VALUE
Author: Screenwriter Agent
Draft date: 2026-09-08
Format: NoosphereScreenplay v0.2
Genre: twist_tales
Global Style: Cinematic

/*== CAST ==
@HOST
dna: Sharp razor-cut silver hair, impeccably tailored charcoal double-breasted suit, cold piercing pale gray eyes, unblinking theatrical stillness, thin arched eyebrows, hands clasping a vintage brass pocket watch in a stark black void.
sex: male
age: 50s
voice: voices/host_narrator_baritone.wav
wardrobe_default: Charcoal three-piece bespoke wool suit with matte black silk tie and polished silver tie-bar.
engine: To dissect human folly with the cold, clinical detachment of a coroner reciting an autopsy report.
tics: Slight upward tilt of the chin before delivering an aphorism; Slow deliberate clasp of both hands at waist height
mask_crack: A micro-tightening at the corner of the mouth when human arrogance reaches its inevitable, self-inflicted demise.
gait: Stationary and anchored in the spotlight pool of the limbo void, executing only slow, deliberate pivots to address the lens.
business_default: Holding and rhythmically winding an antique brass pocket watch between thumb and forefinger
softening_target: An exquisite, polite formal diction that almost resembles warmth until the cruel moral turns.
voice_profile: Rich baritone, mid-Atlantic theatrical cadence, dry, measured, resonant, with clinical clarity.

@HARVEY
dna: Sharply dressed in a slightly rumpled beige camel-hair coat, receding slicked-back brown hair, sharp predatory hawk nose, restless darting eyes, persistent smug smirk that tightens into desperate pallor as his reality unravels.
presence: on_camera
sex: male
age: 40s
voice: voices/harvey_haggler_raspy.wav
wardrobe_default: Beige camel-hair overcoat over a dark navy turtleneck, leather gloves tucked into pocket, gold wedding band on left ring finger.
engine: To conquer every transaction by extracting maximum value while devaluing everything he touches to absolute zero.
tics: Flicking coins between knuckles; Nervously twisting gold wedding band on left ring finger; Licking dry lips before naming an insultingly low counter-offer
mask_crack: Voice cracking into a high, wheezing gasp while clutching his trembling chest.
gait: Brisk, predatory swagger that collapses into a staggering, hunched shuffle by Part 4.
business_default: Fiddling with price tags, tossing coins between knuckles, or nervously twisting his wedding band
softening_target: A fleeting desperate pride in providing for a family whose emotional worth he never quantified until it was gone.
voice_profile: Fast-talking, clipped, smug urban timbre that degenerates into hoarse, breathless pleading.

@KEEPER
dna: Weathered ancient skin like cracked parchment, cloud-gray cataracts in one eye, heavy wool tweed waistcoat, wire-rim spectacles resting on a hooked nose, serene immutable half-smile of someone who never negotiates because the ledger balances itself.
presence: on_camera
sex: male
age: 70s
voice: voices/stallkeeper_elderly_gravel.wav
wardrobe_default: Charcoal knitted wool cardigan over a collarless off-white linen shirt, dark canvas apron with pockets for ledger stamps and wax pencils.
engine: Absolute, neutral execution of metaphysical contracts according to the customer's declared valuation.
tics: Slowly dipping steel nib into black iron gall ink; Tapping the brass sign with a worn fingernail
mask_crack: None — unbroken ancient calm, only a slow nod when a deal seals.
gait: Gliding, economical posture behind the mahogany counter with minimal wasted movement.
business_default: Inscribing figures into a massive calfskin ledger with a steel dipping pen and wiping ink with blotting paper
softening_target: Polite grandfatherly courtesy that masks cosmic inflexibility.
voice_profile: Low, gravelly, quiet whisper with immutable gravitational weight.

== PROPS ==
$BRASS_SIGN: A polished heavy rectangular brass countertop sign (15cm x 6cm) on an integral brass easel, deeply etched with crisp black enamel serif lettering reading: 'ALL VALUATIONS FINAL'.
  placement: surface({stall_counter_zone}, center)
  role: solving_clue
  clue: true

$LEDGER: A massive antique ledger bound in aged brown calfskin with brass corner protectors and thick cream parchment leaves ruled in red ink.
  placement: surface({stall_counter_zone}, north_center)

$STEEL_NIB_PEN: A long vintage ebony wood dip pen fitted with a sharp split steel nib stained with black ink.
  placement: held(@KEEPER)

$INKWELL: A heavy square cut-crystal inkwell with a hinged brass lid containing black iron-gall ink.
  placement: surface({stall_counter_zone}, north_east)

$VITALITY_VIAL: A miniature teardrop-shaped glass phial sealed with red wax, filled with a swirling amber liquid that radiates a soft warm glow.
  placement: surface({stall_counter_zone}, center)

$DIAMOND_NECKLACE: An exquisite platinum chain suspending a pristine 5-carat pear-cut diamond that catches and splinters light into blinding flashes.
  placement: surface({display_case_zone}, center)

$COINS: Two standard silver-colored 25-cent US quarters, slightly worn at the edges.
  placement: held(@HARVEY)

$ONE_DOLLAR_BILL: A single crumpled, creased United States one-dollar bill with faded green ink.
  placement: held(@HARVEY)

$CASH_ENVELOPE: A thick manila bank envelope bursting with banded stacks of crisp one-hundred dollar bills.
  placement: held(@HARVEY)

$SMARTPHONE: A sleek black modern smartphone in a leather folio case displaying glowing lock-screen notifications.
  placement: held(@HARVEY)

$HOST_POCKET_WATCH: An intricate antique 18k open-face brass pocket watch on a braided gold fob chain, ticking with rhythmic mechanical precision.
  persists: true
  placement: held(@HOST)

== ZONES ==
{stall_counter_zone}
posture: standing
furniture: mahogany sales counter with green baize inlay
facing: south
wall: north
role: primary_seating

{customer_standing_zone}
posture: standing
furniture: open floor before counter
facing: north
wall: south
role: entrance

{display_case_zone}
posture: standing
furniture: illuminated glass display vitrine
facing: west
wall: east
role: secondary

{curtain_threshold_zone}
posture: standing
furniture: heavy velvet curtain doorway
facing: north
wall: south
role: entrance

== SETS ==
#CURIOSITY_MARKET_STALL
slug: INT. CURIOSITY MARKET STALL - NIGHT
set_id: curiosity_market_stall
desc: A claustrophobic, dimly lit antique stall nestled in a fog-shrouded Victorian covered arcade. Heavy velvet drapes, weathered mahogany counter, brass display cases filled with glowing oddities, and a pendulum clock ticking softly on the wall.
size_m: [5.0, 4.0, 3.0]
zones: {stall_counter_zone}, {customer_standing_zone}, {display_case_zone}, {curtain_threshold_zone}
walls:
  north: Floor-to-ceiling dark walnut shelving filled with glass bell jars, antique balance scales, and dusty leather-bound folios.
  south: Heavy pleated burgundy velvet curtains framing the stall doorway opening onto cobblestone arcade.
  east: Glass-fronted display cabinet lit by internal filament bulb, displaying jewelry and glowing glass vials.
  west: Weathered brick wall with mounted brass pendulum clock ticking steadily, brass coat hooks, and hanging parchment charts.
lighting:
  key: Warm 2700K pendant pool directly over the center counter (400 lux)
  fill: Cool blue-green ambient fill spilling from curtain threshold (50 lux, 5600K)
  contrast: 8:1
  palette: Mahogany, deep burgundy, polished brass, tarnished gold, inky black
  film: Fujifilm Superia 400

== SERIES ==
series_id: twist_tales_s01
episode: 1
standing_set: host_limbo_void
recurring_cast: @HOST
series_persists: $HOST_POCKET_WATCH
series_anchors: Limbo spotlight pool with pitch black surround, Tick of an unseen metronome / pendulum clock, Host's bespoke charcoal three-piece suit and pocket watch

==*/

#CURIOSITY_MARKET_STALL

>> host_prologue | part: 1

In the stark limbo void, a single cold overhead spotlight cuts through the pitch black. @HOST stands unblinking, methodically winding the vintage brass $HOST_POCKET_WATCH between thumb and forefinger.

HOST
(addressing lens)
Meet Harvey Vance. A man who measures victory not by what he gains, but by how little he surrenders. For Harvey, every truth is flexible, every vow negotiable. Because in his world... a bargain is a mirror with a price tag.

@HOST snaps the watch shut with a sharp metallic click.

>> market_entry | part: 1 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {curtain_threshold_zone} -> {customer_standing_zone} standing, entering
    @KEEPER: {stall_counter_zone} standing

Heavy burgundy velvet curtains part as @HARVEY steps into the dimly lit antique stall, swaggering up to the counter. Behind the counter, @KEEPER stands serene, resting his hands near the massive open $LEDGER and the heavy cut-crystal $INKWELL. On the mahogany wood sits a luminous amber $VITALITY_VIAL and a polished countertop $BRASS_SIGN.

HARVEY
Thirty years of guaranteed health in a bottle? Name your price, old man.

KEEPER
Here, the cost is whatever your vigor is worth to you. Declare its value.

>> lowball_health | part: 1 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {customer_standing_zone} standing
    @KEEPER: {stall_counter_zone} standing

@HARVEY smirks, pulling two silver $COINS from his coat pocket and flicking them between his knuckles before slapping them onto {stall_counter_zone} right beside the $BRASS_SIGN.

INSERT SHOT: CLOSE ON $BRASS_SIGN reading 'ALL VALUATIONS FINAL' beside the glowing $VITALITY_VIAL on {stall_counter_zone}.

HARVEY
Health is just flesh and bone. Cheap machinery. Fifty cents is generous.

KEEPER
Fifty cents recorded.

>> seal_vigor | part: 1 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {customer_standing_zone} -> {display_case_zone} standing, approaching
    @KEEPER: {stall_counter_zone} standing

@KEEPER dips the ebony $STEEL_NIB_PEN into the $INKWELL, scratching the fifty-cent valuation into the $LEDGER. @HARVEY snatches the $VITALITY_VIAL from {stall_counter_zone}, downs the elixir, and shudders as golden warmth floods his veins. Striding over to {display_case_zone}, his predatory eyes lock onto a radiant $DIAMOND_NECKLACE.

HARVEY
Now that... is real treasure.

>> appraisal_marriage | part: 2 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {display_case_zone} -> {customer_standing_zone} standing, approaching
    @KEEPER: {stall_counter_zone} standing

@HARVEY returns to {customer_standing_zone}, pointing toward the gleaming $DIAMOND_NECKLACE inside the illuminated vitrine at {display_case_zone}.

HARVEY
My tenth anniversary is tonight. I'll take that platinum diamond.

KEEPER
Priceless stones require an honest appraisal. What is your marriage worth?

>> the_dollar_vow | part: 2 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {customer_standing_zone} standing
    @KEEPER: {stall_counter_zone} standing

@HARVEY lets out a harsh, derisive bark of laughter. He twists the gold ring on his finger, reaches into his camel-hair coat, and pulls out a single crumpled $ONE_DOLLAR_BILL. He drops the bill on {stall_counter_zone} directly in front of the $BRASS_SIGN.

HARVEY
Domestic romance is sentimental fluff. A marriage is worth a buck at most.

KEEPER
One dollar sworn. The ledger accepts your appraisal.

>> cost_unseen | part: 2 | axis: HARVEY<->KEEPER | a_side: west
  blocking:
    @HARVEY: {customer_standing_zone} -> {display_case_zone} standing, approaching
    @KEEPER: {stall_counter_zone} standing

@KEEPER takes his $STEEL_NIB_PEN and scripts the one-dollar valuation across the crisp parchment leaf of the $LEDGER. @HARVEY crosses to {display_case_zone} and lifts the dazzling $DIAMOND_NECKLACE. Suddenly, his pocket vibrates violently. He pulls out his $SMARTPHONE.

INSERT SHOT: CLOSE ON $SMARTPHONE screen buzzing on {customer_standing_zone}, displaying the cold divorce filing notification.

HARVEY
Papers served? She emptied the house...

>> dismiss_coincidence | part: 2 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {display_case_zone} -> {curtain_threshold_zone} standing, exiting
    @KEEPER: {stall_counter_zone} standing

A sharp spasm rips through @HARVEY's chest; he wheezes, pressing a hand to his sternum. He glances at the $BRASS_SIGN gleaming under the pendant light, sneers, and clutches the $DIAMOND_NECKLACE tight. In the glass vitrine, his reflection flickers pale and hollow, but he forces a mocking laugh.

HARVEY
Bad timing and cheap nerves. I still walked away with a fortune.

>> desperate_return | part: 3 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {curtain_threshold_zone} -> {customer_standing_zone} standing, entering
    @KEEPER: {stall_counter_zone} standing

The velvet drapes at {curtain_threshold_zone} burst open. @HARVEY staggers into the stall, gray-skinned, coughing violently into his sleeve as blood flecks his lip. He collapses against {stall_counter_zone}, clutching the $DIAMOND_NECKLACE and the empty $VITALITY_VIAL.

HARVEY
My chest... I can't breathe! My wife won't even look at me!

KEEPER
The world reflects what the ledger records, Mr. Vance.

>> cash_plea | part: 3 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {customer_standing_zone} standing
    @KEEPER: {stall_counter_zone} standing

Trembling, @HARVEY pulls a bulging manila $CASH_ENVELOPE from his coat and slams it onto {stall_counter_zone} before @KEEPER.

HARVEY
Ten thousand dollars! Cash! Take it all back—give me my lungs! Give me my marriage!

>> the_immutable_rule | part: 3 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {customer_standing_zone} standing
    @KEEPER: {stall_counter_zone} standing

@KEEPER does not touch the money. With calm, deliberate precision, he extends an ancient finger and taps the heavy metal of the $BRASS_SIGN.

INSERT SHOT: CLOSE ON @KEEPER's weathered fingernail firmly tapping the engraved black letters of $BRASS_SIGN.

KEEPER
No returns. All valuations final. We do not cancel sales, Mr. Vance.

HARVEY
Then what do I do?!

KEEPER
We repurchase.

>> opening_calculation | part: 3 | axis: HARVEY<->KEEPER | a_side: west
  blocking:
    @HARVEY: {customer_standing_zone} standing
    @KEEPER: {stall_counter_zone} standing

@KEEPER turns the massive page of the $LEDGER and dips the $STEEL_NIB_PEN into the dark iron-gall ink of the $INKWELL on {stall_counter_zone}, calculating the liquidation figures.

KEEPER
We gladly liquidate your assets... at your own sworn market valuation.

>> liquidation_trap | part: 4 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {customer_standing_zone} standing
    @KEEPER: {stall_counter_zone} standing

@KEEPER points the tip of his $STEEL_NIB_PEN to the entries in the $LEDGER. He pulls the $COINS and the crumpled $ONE_DOLLAR_BILL from beneath the counter, sliding them across the mahogany wood of {stall_counter_zone}.

KEEPER
Your sworn appraisal: fifty cents for your health, one dollar for your wife's love. Total liquidation: one dollar and fifty cents.

>> biological_collapse | part: 4 | axis: HARVEY<->KEEPER | a_side: east
  blocking:
    @HARVEY: {customer_standing_zone} standing
    @KEEPER: {stall_counter_zone} standing

@KEEPER reclaims the $DIAMOND_NECKLACE and the empty $VITALITY_VIAL onto {stall_counter_zone}. At {customer_standing_zone}, @HARVEY's knees buckle. He collapses to the floor, gasping for shallow sips of air, staring in horror at the coins and single bill in his withered palm.

INSERT SHOT: CLOSE ON $COINS and $ONE_DOLLAR_BILL sliding across the dark wood of {stall_counter_zone} into @HARVEY's trembling, withered palm.

HARVEY
No... please... I lied...

KEEPER
The ledger never bargains.

>> host_epilogue | part: 4

In the stark black limbo void, the spotlight tightens on @HOST. He stands unblinking, slowly winding the vintage brass $HOST_POCKET_WATCH.

HOST
(addressing lens)
Harvey Vance got exactly what he haggled for. A life stripped down to its declared worth. For in the marketplace of human folly, a price tag is a mirror with a bargain.

@HOST tilts his chin with a dry, chilling half-smile, snapping the pocket watch shut.

FADE OUT.
