# Capability Test Prompts

There is one writer prompt for each capability axis in [TEST_MATRIX.md](TEST_MATRIX.md). Each prompt builds on the [STORY_IDEAS.md](STORY_IDEAS.md) pitch that stresses that axis hardest.

You do **not** need to include a `TEST FOCUS:` paragraph in `--prompt`. The writer pipeline (`resolve_automatic_capability_constraints` in `nss_compiler.py`) automatically derives the cast, blocking, set/lighting, and camera-coverage boundary conditions from each genre's `capability_profile` in `genres/<genre_id>/genre.json` combined with the story premise (and you can optionally pass `--axis <AXIS>` to force a specific capability variant). Legacy prompts containing `TEST FOCUS:` remain 100% supported for backward compatibility.

The prompts contain no `"`, `$`, `` ` `` or `!`, so the commands can be pasted into bash as-is.

| Axis                                                 | Genre                  | Base story             |
| ---------------------------------------------------- | ---------------------- | ---------------------- |
| [`C0`](#c0--zero-on-camera-humans)                   | `epistolary_drama`     | Care Instructions      |
| [`C1`](#c1--single-on-camera-character)              | `open_line`            | Second Bell            |
| [`C2`](#c2--two-on-camera-characters-sharing-frames) | `one_room_mystery`     | Left-Handed Coffee     |
| [`CS`](#cs--serial-cast)                             | `oral_history`         | Finish Each Other's    |
| [`VO`](#vo--off-screen-voices-with-audio-beds)       | `midnight_dj`          | Requests               |
| [`NH`](#nh--non-human-identity)                      | `faux_nature_doc`      | The First Individual   |
| [`PL`](#pl--posture-locked-seated-characters)        | `dinner`               | The Standing Toast     |
| [`MV`](#mv--movement--posture-transitions)           | `one_room_mystery`     | Hard Water             |
| [`FX`](#fx--declared-fixed-cameras-only)             | `security_cam`         | Feng Shui              |
| [`POV`](#pov--first-person-camera)                   | `bodycam_dispatch`     | Thirty Feet            |
| [`LA`](#la--lens-address)                            | `emergency_broadcast`  | Prompter               |
| [`IN`](#in--prop-inserts--hand-interaction)          | `interrogation`        | Bag Seven              |
| [`PS`](#ps--prop-state-progression)                  | `time_loop_room`       | The Deposit            |
| [`MS`](#ms--multiple-sets)                           | `twist_tales`          | Closing Time           |
| [`MT`](#mt--set-free-montage-with-veracity--motifs)  | `heist_reconstruction` | The Casserole Job      |
| [`FR`](#fr--frame-reuse--continuity-anchors)         | `time_loop_room`       | The Inventory          |
| [`GR`](#gr--graphics--text-overlays)                 | `emergency_broadcast`  | The Crawl Knows First  |
| [`DG`](#dg--degraded-look)                           | `analog_horror`        | Property of Video Barn |
| [`LT`](#lt--hard--motivated-lighting)                | `bathysphere_descent`  | Bloom                  |

---

### C0 — Zero on-camera humans

**Why this story:** the hardest version of a "no humans" rule is a story that is full of hands. Two correspondents must be told apart by their hands alone, and no face or full body may ever leak into a frame.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre epistolary_drama \
  --prompt "Care Instructions: a dying botanist leaves letters tucked among her greenhouse pots for whoever inherits the glasshouse, practical care instructions that keep sliding into confessions about the daughter she drove away. From part 2 the estate's young caretaker, hired sight-unseen, answers each note on the workbench, makes a costly pruning mistake in part 3 that nearly kills the rarest night-blooming specimen, and discovers in part 4 that the final sealed envelope was addressed to her by name all along." \
  --auto-complete
```

Example script: /run/media/leon/oldlarge/Downloads/shots/scripts/writer/output/epistolary_drama_20261102_124858/care_instructions.nss.md

### C1 — Single on-camera character

**Why this story:** the hourly bells give the story a natural reason to show one face across several hours of changing light. That tests identity drift and the every-8-shots re-anchoring over a long shot list.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre open_line \
  --prompt "Second Bell: cathedral bells ring on the hour directly across the plaza from a crisis negotiator's covert office window, then echo through the caller's phone a half-second later, counted like thunder after lightning at five seconds to the mile, putting him within two blocks as the echo tightens toward a single chime. She thinks she is secretly timing the bells to guide a tactical team to his hostage and bends protocol to keep him talking instead of evacuating, until the final hour from dusk to deep night reveals the reversal: there is no hostage, and her own unmuted mic has been carrying the window bells back to him first so he could triangulate her floor." \
  --auto-complete
```

### C2 — Two on-camera characters sharing frames

**Why this story:** the clue is a physical handoff between two characters inside one frame. That is the hardest two-person case for eyeline, the 180° axis and sequential inpainting.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre one_room_mystery \
  --prompt "Left-Handed Coffee: two mugs on the kitchen table, one with a lipstick print, both handles turned the way a right-handed person sets them down while carrying both. The deceased was left-handed and, per the suspect, made both cups herself. When the suspect dismantles the detective's initial timeline theory, the detective concedes defeat at the door and politely asks him to hand over a cup for the lab, watching which hand he passes it with." \
  --auto-complete
```

### CS — Serial cast

**Why this story:** two estranged brothers with a family resemblance are cut against each other, sentence by sentence. This is the strongest test of keeping each person locked to their own setup without identities bleeding across the cut.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre oral_history \
  --prompt "Finish Each Other's: two estranged brothers, interviewed separately on opposite coasts, about the family boatyard they refuse to co-own. Neither will say the other's name, each blaming the other for their father's final debt, while the edit catches them completing each other's sentences across the cut until their mother's part 3 revelation and the part 4 supercut force a costly concession." \
  --auto-complete
```

### VO — Off-screen voices with audio beds

**Why this story:** the pitch needs several clearly different off-screen voices, each with its own in-car audio bed, while only one face is ever on screen. That tests voice selection, the voice-conversion chain and the rule that voice-only characters never appear in frame.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre midnight_dj \
  --prompt "Requests: the dedication segment on a storm night when cell towers are down, and someone keeps requesting the same song for the same woman in different voices from different highway payphones and landlines. After the host mistakenly airs the second dedication thinking it is a harmless prank, he realizes each call contains a live detail about her car that only someone tailing her could know, and in part 4 he sacrifices his broadcast license by cutting the music to warn her over the transmitter." \
  --auto-complete
```

### NH — Non-human identity

**Why this story:** the premise is a species whose members look identical, except for one individual with a mark. That directly tests the `identity: species` rule and whether an individual's mark persists across shots.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre faux_nature_doc \
  --prompt "The First Individual: echo moths are perfectly identical, with no markings and no size variance, a species that cannot tell itself apart and has never needed to. Then one hatches with a mark: first the colony mimics her flight, then exiles her to the outer rock when predators lock onto her contrast, until a night storm scatters the swarm and her visible wing becomes the only beacon they can follow home." \
  --auto-complete
```

### PL — Posture-locked seated characters

**Why this story:** toasts invite a video model to make characters stand up. Requiring every toast to be made seated gives the posture-protection rule an adversarial test.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre dinner \
  --prompt "The Standing Toast: a woman notices that everything her dinner companion toasts comes true by the next course: the rain letting up, getting the good table. In part 2 she sceptically tests the rule with a selfish toast of her own and accidentally binds herself into the meal's contract ceremony, where each clink is a signature escalating toward a final clause engraved on the band of her glass, until she reverses the terms in part 4 by refusing to clink." \
  --auto-complete
```

### MV — Movement / posture transitions

**Why this story:** the detective demonstrates the clue by boiling the kettle twice, which forces repeated trips across the room and sit-stand transitions. That tests beat keyframes, slot zones and start/end frame continuity.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre one_room_mystery \
  --prompt "Hard Water: a suspect says the apartment kettle has not been used since the deceased last made tea. Disguising the test as polite manners while letting the suspect think his alibi is holding, the detective boils the kettle twice during the interview to make tea, then turns at the front door to show how fresh limescale only forms on the inside of the lid when water is boiled and immediately snapped shut in a panic." \
  --auto-complete
```

### FX — Declared fixed cameras only

**Why this story:** the same fixed cameras are revisited across three weeks of timestamps while the furniture moves. Any drift in camera framing is immediately visible against the furniture changes.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre security_cam \
  --prompt "Feng Shui: over three weeks of archived footage the furniture in an office lobby migrates, a plant, a bench, a standing sign, each moved a foot at a time by cleaners, deliveries and maintenance. The night-shift reviewer initially dismisses the clips as petty facilities reorganization, until the final timestamp reveals that every camera sightline now stops two feet short of the server-room door—and the last clip is live tonight." \
  --auto-complete
```

### POV — First-person camera

**Why this story:** the whole film is a first-person walk through a dark warehouse, with the officer's own hands and flashlight in frame. That tests eye height, walking pace and keeping the operator's body out of shot.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre bodycam_dispatch \
  --prompt "Thirty Feet: a patrol officer enters a dark warehouse alone because a flooded underpass has delayed backup and an open 911 line came from inside. His flashlight reaches thirty feet while the building stretches two hundred; after he makes the mistake of calling out his aisle number, dispatch checks the echo timestamps and realizes something in the dark is moving only when his beam sweeps, keeping one aisle behind him." \
  --auto-complete
```

### LA — Lens address

**Why this story:** the anchor must alternate between looking straight into one camera and deliberately avoiding another. That makes gaze direction the subject of the film.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre emergency_broadcast \
  --prompt "Prompter: during a live crisis bulletin the teleprompter begins interleaving private instructions into the copy: authorities urge calm, SMILE NOW, traffic on the interchange. The anchor obeys the first few to protect the producer held on the studio intercom, then reads DO NOT LOOK AT CAMERA TWO and must use her off-air script checks to slip a warning without ever letting her eyes meet the hijacked second lens." \
  --auto-complete
```

### IN — Prop inserts & hand interaction

**Why this story:** six evidence bags are revealed one by one by the interrogator's hand, and a seventh stays untouched in every wide shot. That tests insert accuracy, sleeve wardrobe and prop continuity together.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre interrogation \
  --prompt "Bag Seven: six evidence bags on the table, revealed one by one as each forces the suspect to pivot his alibi from denial to self-defense to blaming an accomplice. When the sixth bag fails to secure a full confession, the interrogator reaches for the seventh bag that has sat untouched at his elbow the whole film, and the suspect confesses everything to stop him opening it—before we see it is empty." \
  --auto-complete
```

### PS — Prop state progression

**Why this story:** one object disappears permanently each loop. That gives a cumulative state that can be checked by simply counting the objects left in each loop.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre time_loop_room \
  --prompt "The Deposit: a widow loops her late husband's study, and each reset one of his belongings is gone, permanently. After wasting early loops trying to lock the desk to hoard the objects, she realizes the loop charges one memory per borrowed day and chooses to walk out while their framed wedding photo is still left on the desk to carry forward." \
  --auto-complete
```

### MS — Multiple sets

**Why this story:** one host and one guest move across three sets: the limbo set plus two rooms of the bar. That tests set assignment per beat and identity carried across sets.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre twist_tales \
  --prompt "Closing Time: a workaholic bar owner who has never once closed early is visited nightly by a patron who lingers past last call, a familiar face she cannot place. Each night he leaves exact change for a drink priced from a menu she retired years ago. Her bar sits on a boundary, and her flaw of never closing is the only reason the departed have anywhere to finish their drink. The night she recognizes him in the back-office menu photo, she must choose between locking up early or pouring for him till dawn. She pours." \
  --auto-complete
```

### MT — Set-free montage with veracity & motifs

**Why this story:** every heist step is shown twice, once as planned and once as it really happened. That gives a direct side-by-side check of motif and flashback-cast continuity across the montages.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre heist_reconstruction \
  --prompt "The Casserole Job: full heist grammar applied to a church potluck. A widow reconstructs, for her horrified adult son, the operation by which she and three accomplices stole back her own casserole dish from the woman who borrowed it in 1994. The plan plays like Ocean's Eleven; under her son's cross-examination the truth is farce: the wrong cabinet, a locked fellowship hall, a getaway on mobility scooters. The part-4 sting: the dish she retrieved is not hers either." \
  --auto-complete
```

### FR — Frame reuse / continuity anchors

**Why this story:** the room's anchors break one per loop. The canonical wake frame must stay identical except for exactly one authored change per loop.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre time_loop_room \
  --prompt "The Inventory: a night-shift stocktaker loops a storeroom and leans on the loop's one comfort, the anchors, the things that are always the same. Then the wall clock resets to 3:32 instead of 3:33, and when he tries to force the hands back in loop 2 the decay accelerates across the room, one anchor per loop, turning his inventory clipboard into a countdown to walk out before the room forgets there was ever a door." \
  --auto-complete
```

### GR — Graphics / text overlays

**Why this story:** the text in the news ticker carries the plot, and the graphics switch on and off with on-air state. That tests legibility, correct text and on/off-air gating.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre emergency_broadcast \
  --prompt "The Crawl Knows First: every headline in the ticker comes true, but the timestamps show the crawl publishing them before the wire reports. Off-air in part 2 the anchor tests it by typing a small, falsifiable line into the queue, only for it to come true with unintended collateral damage in part 3, forcing her to improvise on-air in part 4 when the final unlogged queue item names the station itself." \
  --auto-complete
```

### DG — Degraded look

**Why this story:** each tape generation recorded over the last gets more degraded. That tests a consistent look that must get monotonically worse.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre analog_horror \
  --prompt "Property of Video Barn: an employee training tape locked in an escalating edit war. Manager Dale's original modules are taped over piecemeal by Assistant Manager Kath's corrections, re-corrected by Dale, each generation more degraded and more petty: Module 4, Rewinding, PROPERLY, Kath. Pure deadpan, until the final generation, recorded over both by a third, newer voice, cheerfully beginning Module 1 in a store the closing card dates two years after Video Barn's liquidation." \
  --auto-complete
```

### LT — Hard / motivated lighting

**Why this story:** the only changing light comes from bioluminescence outside the porthole, while the interior instrument light stays fixed. That tests motivated, progressive lighting against a stable baseline.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre bathysphere_descent \
  --prompt "Bloom: below 2,500 feet the bioluminescence starts organizing, patterns at the glass, then rhythms, then something like signal. The biologist sees a species; the pilot sees a warning. Using the dive log's baseline photometer readings from part 1, the biologist flashes an instrument light back in part 2 to prove intelligence, inadvertently drawing the massive host organism behind the lures right up to the porthole." \
  --auto-complete
```

---

## Promoted Capability Genres (formerly Gap Prompts)

These five capability domains (`family_ensemble`, `golden_hour_exterior`, `transit_ride`, `contact_drama`, `walk_and_talk`) are now first-class genres with their own `genres/<genre_id>/genre.json` (including `capability_profile`), architect rules in `genre_prompts.py`, and story fixtures in [STORY_IDEAS.md](STORY_IDEAS.md).

Where the standing-set catalog already has a suitable set, the command pins it with `--set-id`. That keeps set generation out of the test.

| Capability                                                                      | Genre ID               | Set                    | Story                      |
| ------------------------------------------------------------------------------- | ---------------------- | ---------------------- | -------------------------- |
| [Three or more characters in one frame](#three-or-more-characters-in-one-frame) | `family_ensemble`      | `house_dining_room`    | The Seating Chart          |
| [Exteriors / daylight](#exteriors--daylight)                                    | `golden_hour_exterior` | `front_porch_driveway` | For Sale By Owner          |
| [Vehicles in motion](#vehicles-in-motion)                                       | `transit_ride`         | `subway_car`           | Next Stop                  |
| [Physical contact / action](#physical-contact--action)                          | `contact_drama`        | `locker_room`          | Wraps                      |
| [Continuous multi-room walking](#continuous-multi-room-walking)                 | `walk_and_talk`        | _(generated)_          | The Walkthrough            |
| [16:9 delivery](#169-delivery--not-a-story-gap)                                 | —                      | —                      | Not a story gap; see below |

### Three or more characters in one frame

**Why this story:** four siblings at a six-seat table (the catalog lists `table_seated_3_to_6p` as compatible with this set) must share wide shots and three-shots. That tests inpainting four separate characters into one frame, eyelines that follow the speaker, and identities staying with the right seats.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre family_ensemble \
  --set-id house_dining_room \
  --prompt "The Seating Chart: four adult siblings meet at their late father's dining table to read the handwritten seating chart he left for his own funeral lunch. Who sits beside whom is his final verdict on each of them; in part 3 the eldest tries to swap place cards to hide his estrangement, and in part 4 the youngest proves from the ink date that the chart was written before the falling-out everyone blamed her for." \
  --auto-complete
```

### Exteriors / daylight

**Why this story:** an argument on the front lawn, filmed entirely outdoors in low sun. Reverse angles have to keep the sun direction, shadow direction and backlit faces consistent, with sky, wind and moving water in frame.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre golden_hour_exterior \
  --set-id front_porch_driveway \
  --prompt "For Sale By Owner: on a hot late afternoon a man stakes a for-sale sign into his front lawn, and the neighbor who watered that lawn every summer while he worked abroad walks over to object. The lawn, the sprinkler and twelve years of favors are the argument. The turn: the realtor phone number on the sign belongs to the neighbor's estranged daughter, and selling the house is the only way to bring her back to the street." \
  --auto-complete
```

### Vehicles in motion

**Why this story:** a moving train seen from inside, the only moving-vehicle set in the catalog. It tests window motion that matches the direction of travel on both sides, light sweeping through the car, and body sway, plus a clean switch to stillness at the station stops.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre transit_ride \
  --set-id subway_car \
  --prompt "Next Stop: two strangers on an evening subway train realize they carry identical envelopes from the same law firm, each told to open it only after their stop. In part 2 one of them bluffs that he is the claimant rather than the witness, and every station they let pass becomes a game of chicken until the final stop reveals their envelopes contain opposite halves of the same settlement clause." \
  --auto-complete
```

> [!NOTE]
> For a car instead of a train, drop `--set-id` and change the premise. The catalog has no car-interior set, so this also tests set generation for vehicles.

### Physical contact / action

**Why this story:** taping a boxer's hands is long, close contact between two people's hands. A shove, a restraining grab and an embrace add the other main kinds of contact, and the tape gives a state that can only progress, never undo. No punch lands, to stay clear of video-model safety filters.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre contact_drama \
  --set-id locker_room \
  --prompt "Wraps: in a gym locker room before his comeback fight, an aging boxer has his hands taped by the trainer who walked out on him ten years ago. Through the tape the trainer feels what the boxer is hiding: a fracture in his right hand—and confesses in part 4 that he threw in the towel ten years ago to hide a medical scan that would have ended the boxer's license for good." \
  --auto-complete
```

### Continuous multi-room walking

**Why this story:** a walk-and-talk through three connected rooms, one after another. It tests geography continuity: what is visible through each doorway, walking beats that cross from room to room, and rooms that look the same when revisited.

The command does not pin a set, because no catalog set has connected rooms. `house_hallway_foyer` is a single corridor, and the `house_*` rooms are separate sets. The test therefore also covers whether set-spec compilation and the set generator can build connected rooms.

```bash
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre walk_and_talk \
  --prompt "The Walkthrough: a realtor gives a final walkthrough of a foreclosed house to a cash buyer who grew up in it and has not said so. Room by room, the buyer quietly catches the realtor fabricating the house's history to cover up the foreclosure, until the realtor realizes who she is when the buyer walks straight to a hidden childhood height mark on the kitchen door frame and names the realtor as the bank's original appraiser." \
  --auto-complete
```

### 16:9 delivery — not a story gap

The director pipeline **already renders and delivers horizontal 16:9**:

- `render_markers.py` defaults to `--resolution 1920x1080`.
- `director-orchestrator.ts` passes `aspectRatio: '16:9'` to the image providers.
- The Sixty Hertz `final_movie.mp4` is 1280×704.

The writer, however, targets vertical 9:16:

- Every `genre.json` declares `vertical_format.aspect_ratio: "9:16"`.
- `system_prompts.py` tells the writer to use "Vertical Video (9:16) Formatting" with Z-axis staging.

So the gap is a **mismatch between the writer and the renderer**, and a story prompt cannot fix it. Pick one target aspect ratio and align the writer prompts and genre configs, or the render and provider settings, to it.
