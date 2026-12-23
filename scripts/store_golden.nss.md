Title: THE LATE SHIFT
Author: Screenwriter John
Draft date: 2026-06-14
Format: Screenplay v0.1
Global Style: Cinematic

/*== CAST ==
@LEO
  dna: 20-something male convenience-store clerk, uniform vest over a
       casual shirt, nametag pinned crookedly, neutral expression
  age: 20s
  voice: voices/LEO.wav
  wardrobe_default: crooked nametag on convenience store vest, tired retail attire

@SARAH
  dna: 30-something female, classic trench coat over casual clothing,
       neutral expression, tidy features
  age: 30s
  voice: voices/SARAH.wav
  wardrobe_default: rain-soaked trench coat

== PROPS ==
$COFFEE_CUP:   generic disposable convenience-store coffee cup
$DOLLAR_BILL:  heavily crumpled US one-dollar bill
$PENNY_JAR:    small clear plastic take-a-penny jar with a few copper coins
$LOOSE_CHANGE: handful of sticky loose coins

== SETS ==
#NEON_MART
  slug: INT. NEON MART - NIGHT
  set_id: convenience_store
  desc: standard convenience store at night, bright fluorescent ceiling
        lights, checkout counter w/ register, coffee station, snack aisles
  size_m: [10, 8, 2.7]
  zones: {counter}, {coffee_station}, {door}
  walls:
    south: storefront glass + door / coffee station
    north: cooler wall / shelving
    east:  shelving
    west:  snack aisles
  lighting:
    key:      overhead_cool_fluorescent 5600K
    fill:     5000K
    contrast: 4:1
    palette:  neon green, cold white, clinical shadows
    film:     Fujifilm Superia 400
==*/

#NEON_MART

The fluorescent lights hum a low, buzzing note.

@LEO leans heavily against the {counter}, the only soul in the store.

>> entry | axis: LEO<->SARAH | a_side: east
The bell above the {door} JINGLES. @SARAH steps inside, rain-soaked,
looking like she hasn't slept in forty-eight hours.

>> coffee
@SARAH crosses to the {coffee_station}, pumps a $COFFEE_CUP full of dark
sludge, and walks towards the {counter}.

>> at_counter | axis: LEO<->SARAH | a_side: east
She sets the $COFFEE_CUP down on the {counter}. She places a $DOLLAR_BILL on {counter} top.

LEO
That's a dollar fifty, ma'am.

SARAH
(staring blankly)
The sign outside says "Coffee, any size, $1.00."

She taps the $PENNY_JAR, fishes out some $LOOSE_CHANGE, and slides it across.

LEO
...Close enough.

>FADE OUT.
