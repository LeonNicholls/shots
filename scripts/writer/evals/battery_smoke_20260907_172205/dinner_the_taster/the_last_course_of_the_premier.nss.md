Title: THE LAST COURSE OF THE PREMIER
Author: Screenwriter Agent
Draft date: 2026-09-07
Format: NoosphereScreenplay v0.2
Genre: dinner
Global Style: Cinematic

/*== CAST ==
@VARGA
dna: Silver hair combed back with severe precision, sharp aristocratic jawline with deep marionette lines, cold predatory gray eyes behind rimless bifocals, upright rigid military posture masking physical frailty, tailored charcoal velvet smoking jacket over an unbuttoned silk shirt.
presence: on_camera
sex: male
age: 60s
voice: Low, gravelly baritone with clipped patrician consonants and an aristocratic rasp..wav
wardrobe_default: Charcoal velvet smoking jacket with satin lapels, pearl-gray silk shirt, tailored black wool trousers, polished oxfords.
engine: Desperation to reclaim absolute sovereign control through theatrical mastery and forced fealty.
tics: adjusting cuff links with thumb and forefinger when thwarted; tapping index finger rhythmically against the rim of his crystal glass; shallow, controlled breathing through his nose
mask_crack: Tremor in his right hand when reaching for the untouched dessert plate, breaking his imperious posture.
gait: Stiff, measured parade-ground pacing; steps with heel-first deliberate weight as if inspecting troops.
business_default: Twirling a heavy gold signet ring on his pinky while inspecting silverware.
softening_target: An old fear of suffocating in the dark, betrayed by an obsessive need for all candles lit.
voice_profile: Low, gravelly baritone with clipped patrician consonants and an aristocratic rasp.

@ELENA
dna: Weathered olive skin with fine crow's feet around hyper-vigilant dark eyes, dark hair streaked with silver pinned in an austere bun, straight spine of a survivor accustomed to remaining motionless for hours, faded linen travel blazer over a high-collar navy blouse, callus on her right thumb from decades of handling silver cutlery.
presence: on_camera
sex: female
age: 50s
voice: Quiet, steady contralto; dry, neutral cadence stripped of emotional inflection..wav
wardrobe_default: Charcoal-navy structured linen travel coat, muted ivory silk scarf tucked into collar, dark trousers, flat leather boots.
engine: Preserving her hard-won autonomy and surviving the shadow of a fallen regime without becoming its casualty.
tics: subconsciously sniffing the air before any plate is placed; swallowing twice before speaking after inspecting food; keeping palms flat against the tablecloth
mask_crack: A momentary micro-pause and slight dilation of her pupils as she looks at the untouched pear glaze.
gait: Silent, gliding economy of motion; light on her soles, minimizing all bodily footprint.
business_default: Polishing her designated silver tasting spoon with a linen napkin edge.
softening_target: A lingering grief for her younger brother who died during Varga's early political purges.
voice_profile: Quiet, steady contralto; dry, neutral cadence stripped of emotional inflection.

== PROPS ==
$SILVER_TASTING_SPOON: An ornate antique 925 sterling silver tasting spoon with an elongated thin handle and polished mirror bowl, engraved with the imperial eagle.
  placement: surface({foot_seat_zone}, right)
  role: solving_clue
  clue: true

$CRYSTAL_WINE_DECANTER: Heavy lead-crystal decanter filled with deep burgundy vintage wine, faceted stopper.
  placement: surface({head_seat_zone}, center)

$WINE_GLASS_VARGA: Faceted crystal goblet filled with red wine, smudged with oily fingerprints.
  placement: surface({head_seat_zone}, left)

$WINE_GLASS_ELENA: Faceted crystal goblet filled with red wine, pristine and untouched.
  placement: surface({foot_seat_zone}, right)

$FIRST_COURSE_BROTH: Shallow porcelain bowl of clear golden consommé with floating herb pearls.
  placement: surface({foot_seat_zone}, center)

$MAIN_COURSE_PHEASANT: Silver serving platter bearing carved roast pheasant breast in rich brown juniper reduction.
  placement: surface({head_seat_zone}, center_right)

$POACHED_PEAR_PLATE: Porcelain dessert plate featuring a spiced poached pear glazed in glossy lavender honey, surrounded by dried lavender sprigs.
  placement: surface({sideboard_zone}, center)

$VILLA_DEED_ENVELOPE: Thick parchment envelope bearing a wax seal of the exiled estate deed offered as her retainer bribe.
  placement: surface({head_seat_zone}, front_left)

== ZONES ==
{head_seat_zone}
posture: seated
furniture: head seat zone area
facing: south

{foot_seat_zone}
posture: seated
furniture: foot seat zone area
facing: north

{table_seat_w_zone}
posture: seated
furniture: table seat w zone area
facing: east

{table_seat_e_zone}
posture: seated
furniture: table seat e zone area
facing: west

{sideboard_zone}
posture: standing
furniture: sideboard zone area
facing: west

{archway_zone}
posture: standing
furniture: archway zone area
facing: west

== SETS ==
#EXILE_VILLA_DINING_ROOM
slug: INT. EXILE VILLA DINING ROOM - NIGHT
set_id: house_dining_room
desc: A heavy, shadow-draped formal dining room in a crumbling Mediterranean exile villa. A polished dark mahogany dining table spans the room beneath a wrought-iron crystal chandelier. High arched north windows look out onto rain-swept cypress trees; an ornate sideboard rests against the west wall and an arched passageway leads toward the dark kitchen.
size_m: [4.5, 5.0, 2.7]
zones: {head_seat_zone}, {foot_seat_zone}, {table_seat_w_zone}, {table_seat_e_zone}, {sideboard_zone}, {archway_zone}
walls:
  north: warm painted dining room wall
  south: warm painted dining room wall
  east: warm painted dining room wall
  west: full, no openings — sideboard is against it
lighting:
  key: pendant warm practical
  fill: 4000K
  contrast: 3:1
  palette: atmospheric moody shadows
  film: Kodak Vision3 500T

==*/

#EXILE_VILLA_DINING_ROOM

Shadows pool beneath the high ceiling of the crumbling villa. Rain slashes against the arched north windows. At the long dark mahogany dining table, a wrought-iron crystal chandelier casts flickering amber highlights over polished silver and porcelain, leaving the empty chairs at {table_seat_w_zone} and {table_seat_e_zone} shrouded in gloom.

>> aperitif_toast | part: 1 | axis: VARGA<->ELENA | a_side: east
  blocking:
    @VARGA: {head_seat_zone} seated, inspecting
    @ELENA: {foot_seat_zone} seated, watchful

@VARGA sits rigid at the {head_seat_zone} in his charcoal velvet smoking jacket, twirling his gold signet ring on his pinky. He lifts the heavy $CRYSTAL_WINE_DECANTER from the table and fills his faceted $WINE_GLASS_VARGA.

INSERT SHOT:
Deep burgundy wine swirls against the crystal facets of $WINE_GLASS_VARGA. Varga's finger taps rhythmically against the glass rim.

VARGA
Twelve years in power, Elena. One learns that loyalty cannot be inherited, only retained. Drink. It is the eighty-six vintage from the southern terraces.

Across the dark mahogany table, @ELENA sits motionless at the {foot_seat_zone}. Her palms rest flat against the bare polished wood beside her untouched $WINE_GLASS_ELENA.

ELENA
A taster never drinks on duty, Excellency. Protocol outlasts the crown.

VARGA
There is no crown here. Only two survivors in a drafty villa. Clear the consommé.

@ELENA picks up the ornate $SILVER_TASTING_SPOON from the dark wood beside her plate. She dips the mirror-polished bowl into the shallow $FIRST_COURSE_BROTH.

ECU:
The polished bowl of $SILVER_TASTING_SPOON submerges into the golden broth, reflecting the flickering chandelier candles without a trace of clouding.

@ELENA raises $SILVER_TASTING_SPOON to her lips, tastes, and swallows twice. She lowers the spoon to the polished mahogany.

ELENA
Clear. Tarragon, chervil, sea salt. Pure.

>> aperitif_bribe | part: 1 | axis: VARGA<->ELENA | a_side: east
  blocking:
    @VARGA: {head_seat_zone} seated, gesturing
    @ELENA: {foot_seat_zone} seated, staring

VARGA
You see? Even in exile, my table remains impenetrable. Yet every night, I listen to the floorboards creak outside that archway. I trust no one in this house. Only you.

@VARGA reaches forward, picks up the thick parchment $VILLA_DEED_ENVELOPE, and slides it firmly across the bare mahogany table toward {foot_seat_zone}.

CLOSE ON:
The red wax seal of $VILLA_DEED_ENVELOPE glides across the dark wood, stopping just short of Elena's fingertips.

ELENA
Then why is your hand trembling on that decanter?

Elena's hyper-vigilant eyes drift past Varga toward the darkened {archway_zone}, where the silhouette of a servant lingers in the shadows.

>> main_course_carve | part: 2 | axis: VARGA<->ELENA | a_side: east
  blocking:
    @VARGA: {head_seat_zone} seated, serving
    @ELENA: {foot_seat_zone} seated, observing

At the {head_seat_zone}, @VARGA carves slices of roast game across the heavy silver platter $MAIN_COURSE_PHEASANT. He firmly shoves the loaded platter $MAIN_COURSE_PHEASANT across the smooth mahogany table until it glides directly before @ELENA at {foot_seat_zone}.

VARGA
The roast pheasant. Juniper berries from the northern ridge. Sign the deed, Elena. The villa's eastern wing is yours. An imperial pension, guaranteed for life.

>> main_course_test | part: 2 | axis: VARGA<->ELENA | a_side: east
  blocking:
    @VARGA: {head_seat_zone} seated, watching
    @ELENA: {foot_seat_zone} seated, testing

@VARGA leans back in his seat at {head_seat_zone}, watching her like a predator.

@ELENA leans forward at {foot_seat_zone} and sniffs the rising steam, her nostrils flaring subtly. She takes the $SILVER_TASTING_SPOON, gathers a bead of juniper reduction from $MAIN_COURSE_PHEASANT, and tests it against her tongue.

INSERT SHOT:
The silver bowl of $SILVER_TASTING_SPOON emerges pristine from the dark brown sauce, gleaming mirror-bright beneath the candlelight.

ELENA
The pheasant is clean. Juniper, roasted butter, garlic.

VARGA
Then swear your oath. Rejoin my household. I have three divisions reorganizing across the border. We reclaim the capital by spring.

ELENA
There are no divisions, Lucian. Only unpaid mercenaries and a dying man carving cold game in the dark.

VARGA
Take the deed! It is more wealth than you will ever see washing linens in the provinces.

@ELENA places two fingers against the $VILLA_DEED_ENVELOPE. With slow, deliberate force, she shoves the envelope and the platter $MAIN_COURSE_PHEASANT back across the bare mahogany to {head_seat_zone}.

ELENA
Stolen gold cannot buy a loyal palate. When the foundation rots, the master always chokes first.

>> dessert_fetch | part: 3 | axis: VARGA<->ELENA | a_side: west
  blocking:
    @VARGA: {head_seat_zone} -> {sideboard_zone} standing, retrieving
    @ELENA: {foot_seat_zone} seated, waiting

@VARGA adjusts his cufflinks with thumb and forefinger, his jaw tightening. He rises from {head_seat_zone} and crosses stiffly to the ornate {sideboard_zone}.

He lifts the domed porcelain dish $POACHED_PEAR_PLATE from the {sideboard_zone}.

>> dessert_standoff | part: 3 | axis: VARGA<->ELENA | a_side: east
  blocking:
    @VARGA: {sideboard_zone} -> {head_seat_zone} seated, returning
    @ELENA: {foot_seat_zone} seated, inspecting

@VARGA returns to {head_seat_zone}, sits, and slides the porcelain dish $POACHED_PEAR_PLATE down the center of the bare mahogany table to rest squarely before @ELENA at {foot_seat_zone}.

VARGA
The final course. Spiced poached pear in lavender honey. A recreation of our coronation banquet. One last clearance, Elena, and our pact is sealed.

@ELENA leans forward slightly at {foot_seat_zone}. Her pupils dilate as her nostrils catch the vapor rising from $POACHED_PEAR_PLATE.

ELENA
Lavender honey. Drawn exclusively from the private apiary jars in your locked pantry.

VARGA
Naturally. Kept under iron lock. Only my personal steward Marcus holds the key to that reserve.

ELENA
Marcus. Who searched my coat at the iron gate. Who barred the villa perimeter to every outsider tonight. And who stands outside that dark archway right now.

VARGA
Why do you hesitate? Dip the spoon. Clear it!

@ELENA lifts $SILVER_TASTING_SPOON and brings the tip of the sterling bowl toward the warm glaze of $POACHED_PEAR_PLATE.

ECU:
The rising vapor strikes the mirror bowl of $SILVER_TASTING_SPOON—the polished sterling finish etches and dulls instantly into a milky, corrosive haze as the distinct aroma of crushed bitter almonds cuts beneath the mountain lavender.

@ELENA stops dead. Without tasting, she turns $SILVER_TASTING_SPOON face-down onto the bare mahogany.

ELENA
The silver etched in two seconds. Hydrogen cyanide. Marcus used mountain lavender to mask the bitter almond tell.

@ELENA shoves the $POACHED_PEAR_PLATE firmly into the center of the mahogany table, leaving the dish stranded between them.

>> the_settlement | part: 4 | axis: VARGA<->ELENA | a_side: east
  blocking:
    @VARGA: {head_seat_zone} seated, trembling
    @ELENA: {foot_seat_zone} seated, impassive

VARGA
Marcus? Impossible! He served my father! If you knew... why warn me? Why spare my life?

ELENA
I did not spare your life out of mercy, Lucian. If you died tonight, your followers would crown you a martyr of the empire.

VARGA
Elena, wait! Do not leave me in this house!

>> the_departure | part: 4 | axis: VARGA<->ELENA | a_side: east
  blocking:
    @ELENA: {foot_seat_zone} -> {archway_zone} standing, exiting
    @VARGA: {head_seat_zone} seated, paralyzed

@ELENA rises smoothly from {foot_seat_zone}. She leaves her untouched $WINE_GLASS_ELENA on the dark wood.

ELENA
Now you will sit in this dark villa, knowing your last servant holds the key to your pantry, wondering which meal will be your execution.

@ELENA walks with silent, gliding grace toward the {archway_zone}. At the threshold, the silhouette of Marcus steps aside in the shadowy corridor, bowing his head in silent deference as she passes unharmed into the rainy night.

INSERT SHOT:
At the {head_seat_zone}, @VARGA sits frozen before the rejected $VILLA_DEED_ENVELOPE. In the foreground, the etched, cloudy bowl of $SILVER_TASTING_SPOON rests beside the untouched $POACHED_PEAR_PLATE as the chandelier candles gutter in the draft.

FADE OUT.
