# Scene Archetype Catalog

A complete reference catalog of recommended archetypes for the scene archetype library, organized by tier. Each entry covers the spatial pattern, dramatic register, recommended camera coverage, dirty/clean considerations, lighting notes, and authoring gotchas.

The catalog is split into three tiers reflecting authoring priority:

- **Tier 1 (v1)** — eight core templates that cover the majority of dramatic two-person scenes. Author these first.
- **Tier 2 (v2)** — broader settings and larger-cast patterns. Authored as gaps surface.
- **Tier 3 (v3)** — deferred patterns requiring infrastructure that doesn't yet exist (animated cameras, background actor systems, period-specific staging conventions).

## Set-Aware Infrastructure Upgrades

All 3D scene archetypes are fully integrated with the dynamic standing set pipeline, featuring two core structural improvements:

1. **Dynamic Surface Z-Snapping**: Instead of using fixed, hardcoded heights for seated characters and table-top/desk-top props, archetypes dynamically scan the spawned standing set for the nearest surface snap points (using standard naming rules such as `table_top_C`, `desk_top_C`, etc.). The archetype then automatically matches the Z-height of all seated postures and prop placements to the actual model's physical height (e.g., matching a dining table vs. a low coffee table).
2. **Multi-Prop Support**: Upgraded from a single `"HERO_PROP"` slot to multiple distinct, numbered slots (`HERO_PROP_1`, `HERO_PROP_2`, etc.) with corresponding dynamic insert cameras (`CAM_insert_hero_1`, `CAM_insert_hero_2`, etc.) to support complex screenplay prop placements and detailed camera staging.

---

## Tier 1: Core v1 Catalog

### 1. restaurant_2p_table

**Pattern.** Two characters seated across a small-to-medium dining table in a public dining space. Hero prop on the table surface (envelope, document, ring box, drink). Strong tradition in dramatic film for confrontation, reveal, breakup, marriage proposal, recruitment scenes.

**Dramatic register.** Confrontational, intimate, transactional, revelatory. The table-as-barrier creates physical distance that mirrors emotional distance; bringing something across the table (an envelope, a hand) crosses that barrier with dramatic weight.

**Spatial geometry.** Square or round table 0.8–1.2m wide; chairs facing center; actors seated at 0.7–0.9m from table center. Eye-level approximately 1.25–1.4m. Actors face each other across the long axis.

**Camera coverage.**

- `CAM_master` — wide establishing, shows table + both actors + restaurant context behind.
- `CAM_2shot` — medium two-shot from one side of the axis, both faces visible in profile or three-quarter.
- `CAM_mcu_a_dirty` / `CAM_mcu_b_dirty` — over-axis MCU with the foreground actor's shoulder cutting frame.
- `CAM_mcu_a_clean` / `CAM_mcu_b_clean` — same composition, off-axis actor hidden, for `isolation` / `internal_moment` / `emotional_climax` beats.
- `CAM_cu_a_clean` / `CAM_cu_b_clean` — tight close-ups, off-axis actor always hidden (camera is geometrically inside their position).
- `CAM_ots_a_over_b` / `CAM_ots_b_over_a` — over-the-shoulder, foreground shoulder occupies 1/4 of frame, eyeline matched to subject's eye snap.
- `CAM_insert_hero` — top-down or 3/4 high-angle on the hero prop on table surface.

**Dirty/clean rule.** MCUs default to `_dirty` for dialogue exchange. CUs are clean-only (camera position is inside the off-axis actor). OTSs are inherently dirty (the shoulder is the point).

**Lighting.** Warm practical-dominated; candle on table is common signature. Key from above-and-side at 2200–2800K; fill at 2800–3200K. High contrast ratio (4:1 to 6:1) suits the dramatic register.

**Variation.** Round vs. square table; banquette vs. paired chairs; fine-dining vs. bistro vs. diner — these are wardrobe/dressing changes, not separate archetypes.

**Gotchas.** Make sure the chair-to-table clearance accommodates the seated character pose (the v2 builder had this bug). Hero prop should be slightly off-center toward one actor — symmetric placement reads as flat.

---

### 2. office_desk_2p

**Pattern.** One character seated behind a desk; one character seated in a chair across the desk, or standing. The desk is a power-and-formality divider — distinct from `restaurant_2p_table` because the geometry is asymmetric: one person owns the space.

**Dramatic register.** Power-asymmetric. Interrogation, performance review, hiring, firing, professional consultation, investigation. The character behind the desk has authority by default; the camera coverage either reinforces this (looking up at them) or subverts it (looking down on them despite their position).

**Spatial geometry.** Desk approximately 1.6m wide × 0.8m deep, height 0.75m. Authority chair behind desk slightly higher than visitor chair (subtle but matters — 5–10cm). Visitor seated approximately 0.4m from desk front edge, or standing 0.6m back. Significant lateral asymmetry: the desk has a "user side" that's cluttered (lamp, papers, computer) and a "visitor side" that's bare.

**Camera coverage.**

- `CAM_master` — wide from the door side, shows desk + both characters + office context (window, bookshelves).
- `CAM_2shot_authority` — medium two-shot favoring the desk-owner's spatial dominance.
- `CAM_mcu_authority_dirty` / `_clean` — MCU of desk-owner, optionally with visitor's shoulder.
- `CAM_mcu_visitor_dirty` / `_clean` — MCU of visitor, optionally with desk-owner's shoulder; often lower angle to emphasize subordination.
- `CAM_cu_authority_clean` / `CAM_cu_visitor_clean` — tight singles, opposite character hidden.
- `CAM_ots_authority_over_visitor` — looking past visitor at desk-owner; common for interrogation scenes.
- `CAM_ots_visitor_over_authority` — reverse OTS; common for performance-review / discomfort framing.
- `CAM_insert_desk_object` — close on whatever's on the desk that matters dramatically (file folder, photo, weapon, contract).
- Optional: `CAM_high_authority` — slight high-angle on desk-owner, undermining their authority for scenes where the script needs that beat.

**Dirty/clean rule.** Standard defaults apply; clean variants used for `isolation`, `revelation`, and `confrontation` peaks.

**Lighting.** Cool overhead office fluorescents (4000–4500K) for procedural settings; warmer practical lamp at 2700K for character-focused scenes; window light from one side for naturalistic moments. Higher contrast for interrogation; flatter for routine.

**Variation.** Government office vs. detective interrogation room vs. boss's corner office vs. therapist's office — wardrobe and set dressing, with the same template. Therapist gets a slightly different variant (chairs perpendicular to desk, desk pushed against wall) — flag as future split if usage warrants.

**Gotchas.** The asymmetry is the entire point of this archetype; don't make it symmetric. The visitor chair and desk-owner chair should not be the same height or style. The desk should be visibly _owned_ (papers, mug, photo frame on the user side).

---

### 3. living_room_2p_seated_facing

**Pattern.** Two characters seated on opposing furniture — couch + armchair, or two armchairs — facing each other across a living-room space, often with a coffee table between them. Distinct from a couch-shared archetype where both occupy the same furniture.

**Dramatic register.** Domestic, intimate, often serious. The classic "we need to talk" geometry. Marriage discussions, parent-child confrontations, breakup conversations, grief, bad news from a friend. Lower-energy than restaurant scenes; the home setting implies safety even when the conversation is hard.

**Spatial geometry.** Furniture spaced 1.8–2.5m apart facing each other. Coffee table between (typically 1.0m × 0.5m, lower than dining table at 0.4m). Actors seated lower than dining height (cushion seat at 0.45m); eye-level approximately 1.1–1.25m. Body language is more open than dining (legs uncrossed, weight back into furniture).

**Camera coverage.**

- `CAM_master` — wide, off-axis, showing both furniture pieces and the room.
- `CAM_2shot` — medium two-shot from the side, both actors in profile or three-quarter.
- `CAM_mcu_a_dirty` / `CAM_mcu_b_dirty` — over the coffee table, dirty MCU.
- `CAM_mcu_a_clean` / `CAM_mcu_b_clean` — clean variants, off-axis actor hidden.
- `CAM_cu_a_clean` / `CAM_cu_b_clean` — tight singles.
- `CAM_ots_a_over_b` / `CAM_ots_b_over_a` — across the coffee table, over-shoulder.
- `CAM_insert_coffee_table` — optional, for hero prop placed on coffee table.
- `CAM_low_a` / `CAM_low_b` — optional low-angle MCU; works well in this archetype because the seated body language allows for it without feeling forced.

**Dirty/clean rule.** This is where clean variants matter most — domestic scenes often hinge on isolated emotional beats where the listener needs to disappear from frame. Default to `_dirty` for active dialogue, switch to `_clean` aggressively for any line tagged `internal_moment`, `revelation`, or `emotional_climax`.

**Lighting.** Mixed-temperature practical-driven. Lamp light at 2700–3000K, possibly window or skylight at 5500K for time-of-day specificity. Lower contrast (2:1 to 3:1) than restaurant; the warmth of home is part of the texture.

**Variation.** Modern apartment vs. period parlor vs. mid-century vs. minimalist — set dressing only. The geometry stays consistent.

**Gotchas.** The coffee table can occlude the OTS sightline if it's too tall or too close — author the template with a low coffee table and verify the OTSs cleanly clear it. If a script calls for a "couch-shared" scene (both on the same couch), this is _not_ the right template — defer to a `living_room_couch_2p_adjacent` archetype (see Tier 2).

---

### 4. kitchen_counter_2p

**Pattern.** Two characters standing on opposite sides of a kitchen island or counter. One often working (chopping, cooking, washing dishes) while the other talks. The activity creates plausible reasons for not making constant eye contact, which is dramatically useful for tense or evasive conversations.

**Dramatic register.** Domestic-mundane, often loaded with subtext. Family conversations, marital tension expressed sideways, heart-to-hearts disguised as casual chat, parents-to-children setups. The activity-while-talking dynamic is the entire dramatic point.

**Spatial geometry.** Counter or island approximately 1.8–2.4m long, 0.9m deep, 0.9m tall. Characters standing on opposing long sides. Eye-level approximately 1.65m. One character has working surface (cutting board, sink); the other has a clean surface (mug, hands flat).

**Camera coverage.**

- `CAM_master` — wide, shows both characters + kitchen context.
- `CAM_2shot_long` — medium two-shot from down the counter axis.
- `CAM_mcu_worker_dirty` / `_clean` — MCU of the active character.
- `CAM_mcu_listener_dirty` / `_clean` — MCU of the non-working character.
- `CAM_cu_worker_clean` / `CAM_cu_listener_clean` — tight singles.
- `CAM_ots_worker_over_listener` / `CAM_ots_listener_over_worker` — OTS pairs.
- `CAM_insert_hands` — close on the working character's hands (chopping, stirring, washing). This is a signature shot for this archetype.
- `CAM_insert_counter_object` — close on something on the counter (mug, knife, document, phone).

**Dirty/clean rule.** Standard rules. The hands insert is hugely valuable for cutting around emotional beats — cut to the hands when the subtext lands rather than the face.

**Lighting.** Cool naturalistic top-down (4000–5000K) typical; window light from one side at 5500K very common. Lower contrast; this is everyday lighting unless the scene is emotionally heightened.

**Variation.** Modern open-plan vs. traditional galley vs. period kitchen — dressing changes only.

**Gotchas.** The activity is what distinguishes this from `bar_counter_2p`. Make sure the working character has a believable activity baked into the template (a cutting board, a pot on the stove). If the template is empty of activity, the archetype loses its dramatic engine.

---

### 5. car_2p_front_seats

**Pattern.** Two characters in the front seats of a car, side by side, both facing forward. The car may be parked or implied-moving; the visual is the same. One driver, one passenger.

**Dramatic register.** Confessional, surveillance, road-trip intimacy, post-event debrief. The forward-facing geometry means characters don't make eye contact during dialogue, which is dramatically distinct — confessions land harder when the listener can't see the speaker's face directly. Common for reveals, apologies, deeply personal admissions.

**Spatial geometry.** Both characters seated at the same height, separated laterally by approximately 0.7m (center console between them). Eye-level approximately 1.2m. Both looking through windshield at neutral middle-distance.

**Camera coverage.**

- `CAM_master` — wide from front, both characters visible through windshield.
- `CAM_2shot_dashboard` — medium two-shot from low/center, looking back at both characters from dashboard position.
- `CAM_mcu_driver` — MCU of driver from the passenger side; passenger may be in frame as foreground bokeh.
- `CAM_mcu_passenger` — MCU of passenger from the driver side; driver in frame as foreground bokeh.
- `CAM_cu_driver_clean` / `CAM_cu_passenger_clean` — tight singles, off-axis character hidden.
- `CAM_profile_driver` / `CAM_profile_passenger` — pure profile from the side window, often used for thinking/listening beats.
- `CAM_through_windshield` — front-on through windshield, both characters visible, a signature shot for this archetype.
- `CAM_rear_back_seat` — from back seat looking forward, both characters from behind/profile.
- `CAM_insert_steering_wheel` / `CAM_insert_glove_box` — small detail inserts.

**Dirty/clean rule.** The "dirty" foreground here is frequently dashboard, steering wheel, or rearview mirror — not the other character. Use clean singles when isolating; use the through-windshield 2-shot when the lack of eye contact is the dramatic point.

**Lighting.** Heavily situational. Daylight scenes use sun direction and dashboard reflection (5500K with bounce); night scenes use streetlight passes (2200–2800K, sodium-vapor warmth) plus dashboard glow (4000K cool blue). Night driving has very specific signature lighting — author the template with a "night_driving" lighting variant in addition to the default daylight.

**Variation.** Different car interiors (sedan, SUV, vintage, truck) — geometry approximately consistent. Parked vs. moving — same template; movement is implied via lighting and sound, not geometry.

**Gotchas.** Don't forget the windshield/window glass — important for sightlines and reflections. The "through windshield" shot is geometrically tricky because the glass curves; tune the camera position so reflections don't obscure the actors. If the script implies driving, keep the steering wheel rotation neutral; rotated steering implies a turn the static frame can't sell.

---

### 6. monologue_solo

**Pattern.** One character speaking — direct-to-camera (documentary, testimonial, narration) or to an unseen listener (off-screen or implicit). Single subject, varied camera angles for editing variety. Critical for narrator-driven content and any format with significant voice-over or testimonial structure.

**Dramatic register.** Confessional, instructive, exhortative, narrative. The character holds the screen alone; everything is about their face, voice, and the texture of their delivery. Common for documentary inserts, sermon-like beats, voice-over intros, character monologues breaking the dramatic flow, and any historical-explanatory format (high relevance for the historical-parallels YouTube format).

**Spatial geometry.** Single character standing or seated. Background is part of the staging — a defined space (study, kitchen, bedroom, outdoors) with depth. Eye-level approximately 1.6m standing or 1.25m seated. The character may face camera (direct address) or 3/4 to camera (testimonial style).

**Camera coverage.**

- `CAM_ws_standing` / `CAM_ws_seated` — wide, character in environment.
- `CAM_ms` — medium, waist-up, environment still readable.
- `CAM_mcu_frontal` — direct address, head and shoulders, looking into lens.
- `CAM_mcu_3q_left` / `CAM_mcu_3q_right` — testimonial style, character looking just off-lens.
- `CAM_cu_frontal` — tight close, eyes locked to lens.
- `CAM_cu_3q_left` / `CAM_cu_3q_right` — tight close, eyes off-lens.
- `CAM_ecu_eyes` — extreme close, eyes only, for landing key emotional moments.
- `CAM_profile_left` / `CAM_profile_right` — pure profile, often used for thinking or transitional beats.
- `CAM_low_3q` — low-angle 3/4, gives subject heroic / authoritative weight.
- `CAM_high_3q` — high-angle 3/4, gives subject vulnerability or smallness.
- `CAM_over_shoulder_blank` — looking past character at empty space, for moments of contemplation or backdrop emphasis.

**Dirty/clean rule.** No dirty/clean problem in this archetype — there's no second character to occlude. All cameras are inherently clean. The variation is angle and lens, not visibility.

**Lighting.** Highly variable by intent. Documentary-style: window light from one side, soft fill (5500K + bounce). Confessional/intimate: practical lamp at 2700K, harder shadows. Heroic: directional key with rim. Testimonial: flat front-soft for clarity. The template should ship with at least three lighting presets: `documentary`, `intimate`, `heroic`.

**Variation.** Setting changes the entire feel: study (intellectual), kitchen (domestic-trustworthy), street/outdoors (urgent/grounded), formal room (authoritative). For the historical-parallels format, consider authoring `monologue_solo_study` and `monologue_solo_outdoor` as separate templates — the lighting and camera options diverge enough.

**Gotchas.** This template's value comes from the _number_ of usable cameras for a single subject. Don't undercount — author 10–12 cameras minimum. Editors cutting monologues need angle variety to avoid jump-cut feel; if the template has only 4 cameras, every monologue will look identical across episodes.

---

### 7. bedside_visitor

**Pattern.** One character in a bed (patient, ill, sleeping, dying, bedridden); one character seated in a chair beside the bed or standing at bedside. Distinct from `bedside_intimate` (Tier 2) where both characters share the bed. The visitor relationship is the dramatic point.

**Dramatic register.** Vigil, illness, dying, comfort, confession, last words. Often hushed, intimate, low-energy. The bed-bound character is geometrically constrained (can't move, can barely turn head); the visitor has all the agency. This asymmetry is the entire dramatic engine.

**Spatial geometry.** Hospital bed or domestic bed (queen size). Patient lying or propped at 30–60° incline; head of bed against wall. Visitor in chair at bedside, approximately 0.4m from edge of bed; chair height puts visitor's eyes slightly above patient's. Patient's eye-level approximately 0.9–1.1m (depending on incline); visitor's eye-level approximately 1.3m seated, 1.6m standing.

**Camera coverage.**

- `CAM_master` — wide, both characters + room context (window, medical equipment, photos).
- `CAM_2shot_over_bed` — medium two-shot from foot of bed, looking up the bed at both characters.
- `CAM_mcu_patient_dirty` / `_clean` — MCU of patient with visitor's shoulder optional.
- `CAM_mcu_visitor_dirty` / `_clean` — MCU of visitor, often looking down at patient (light low-angle).
- `CAM_cu_patient_clean` — tight close, profile or 3/4 frontal as constrained by bed orientation.
- `CAM_cu_visitor_clean` — tight close, looking down (slight high-angle on subject from bed POV).
- `CAM_pov_patient` — looking up at visitor from patient's POV; signature shot.
- `CAM_pov_visitor` — looking down at patient from visitor's POV; signature shot.
- `CAM_ots_visitor_over_patient` — over patient looking at visitor.
- `CAM_insert_hands` — close on hands held, IV line, medication, photo on bedside table.

**Dirty/clean rule.** Patient CUs are clean by default (bed itself is the foreground). Visitor MCUs/CUs follow standard dirty/clean rules. The two POV shots are critical for this archetype — they encode the geometric asymmetry into the cinematography.

**Lighting.** Soft and low. Practical bedside lamp at 2700K, possibly window light at 5500K for time-of-day. Hospital variant: cool overhead at 4000K plus practical bedside warm. Often single-source (window or lamp) for mood.

**Variation.** Hospital, home sickbed, deathbed (period or modern). Different set dressing; same geometry. A `bedside_intimate` (both in bed) is enough geometrically distinct to deserve its own Tier 2 template.

**Gotchas.** Don't make the visitor stand for the whole template — seated is the default, with a `_standing_visitor` variant if needed. The patient's restricted head movement should be reflected in the camera positions: most coverage works around the patient's static head orientation rather than expecting them to turn.

---

### 8. bar_counter_2p

**Pattern.** Two characters seated on bar stools at a bar counter, side by side or with one character at the bar and one standing nearby. Bartender often in background or implied. Hero prop is typically a drink (or two).

**Dramatic register.** Confessional, casual, post-work decompression, romantic-tentative, encounter-with-stranger. Less formal than restaurant; the public-but-intimate setting allows for revealing conversations between people who wouldn't have them at home. Strong tradition for noir, character introspection, and meet-cutes.

**Spatial geometry.** Bar counter approximately 1.5–2.0m long visible, 0.4m deep, 1.1m tall. Bar stools at 0.75m seat height. Characters seated side-by-side approximately 0.8m apart, both facing the bar (forward). Eye-level approximately 1.45m seated. Background includes bottles, bartender area, and depth into the bar space behind.

**Camera coverage.**

- `CAM_master` — wide from across the bar or from bartender side, shows both characters + bar context.
- `CAM_2shot_side` — medium two-shot from one side, both in 3/4.
- `CAM_2shot_bartender_pov` — from behind the bar looking out at both characters; signature shot, gives "the bartender's view" framing.
- `CAM_mcu_a` / `CAM_mcu_b` — MCU of each character; foreground is the bar counter and possibly the other character's shoulder.
- `CAM_cu_a_clean` / `CAM_cu_b_clean` — tight singles.
- `CAM_profile_a` / `CAM_profile_b` — pure profile from behind the bar; gives "watching them watch each other" framing.
- `CAM_ots_a_over_b` / `CAM_ots_b_over_a` — OTS pairs across the side-by-side seating; geometrically tighter than restaurant OTSs.
- `CAM_insert_drink` — close on glass, ice, the slow rotation of a finger around the rim.

**Dirty/clean rule.** Side-by-side geometry means MCUs naturally include the other character as profile foreground — that's already a "dirty" composition. Clean singles work by hiding the adjacent character entirely. OTSs are tight and dirty by nature.

**Lighting.** Low and warm. Practical-dominated: bottles backlit (2200K), pendants over bar (2700K), ambient room very dim. High contrast (6:1+) for noir register; lower for comedic or casual register. Often the single most distinct lighting in the catalog.

**Variation.** Dive bar, hotel bar, speakeasy, cocktail lounge — set dressing changes the register significantly but the geometry holds. The variants are dressing presets within one template, not separate templates.

**Gotchas.** The character not facing camera in profile shots needs to be visibly _engaged_ in the scene (drinking, gesturing, looking sideways at their counterpart) — a flat profile reads as posed. Author the character poses to include subtle activity (lifting a glass, leaning forward).

---

## Tier 2: Expansion Catalog (v2)

Authored as scripts surface gaps in v1 coverage, or as the catalog hit rate dips below target.

### 9. living_room_couch_2p_adjacent

Two characters seated on the same couch, side-by-side, facing roughly forward (toward TV, fire, window) or angled inward toward each other. Distinct from `living_room_2p_seated_facing` because of shared furniture. Dramatically suited for: comfortable familiarity, sleepy intimate conversation, watching-something-together-while-talking, hand-holding moments. Coverage emphasizes 2-shot stability, profile pairs, and the intimate detail (clasped hands, shared blanket).

### 10. table_seated_3_to_6p

Generalization of `dining_table_4p`. Family or group dinner with flexible slot count. Slots `ACTOR_A` through `ACTOR_F`, of which 3–6 are required-fillable and the remainder unbound. Camera coverage scales: master, end-of-table 2-shots, individual MCUs, several OTS pairings between adjacent or facing characters, insert on shared center prop. Critical for family drama, ensemble scenes, holiday confrontations. Archetype-internal "head of table" position carries dramatic weight — slot the patriarchal/matriarchal character there explicitly.

### 11. threshold_2p

Generalization of `doorway_standoff_2p`. One character inside a space, one in the threshold (door, gate, window, archway). Standard coverage: master from either side, MCU pair, the OTS-from-inside-looking-out and the OTS-from-outside-looking-in, the "threshold itself" shot showing both framing the boundary. Used for refusals, departures, returns, intrusions, and any scene where the dramatic point is whether someone crosses a line.

### 12. vertical_separation_2p

Generalization of `stairwell_descent`. Two characters with significant vertical separation — staircase, balcony-to-floor, cliff edge, ladder, raised platform. The geometric asymmetry encodes power or danger or distance. Coverage: master showing both heights, low-angle on upper character (heroic or threatening), high-angle on lower character (vulnerable or supplicant), and the reverse — high-angle on upper (undermined) / low-angle on lower (defiant). The high/low rhetoric is the entire point.

### 13. bench_park_2p

Two characters seated outdoors on a bench, side-by-side. The outdoor setting gives natural justification for not facing each other directly. Coverage: master with environment, profile 2-shot, MCU pair shot from in front (camera in the trees / off-bench), individual profiles, the "what they're looking at" reverse shot. Suited for: reflection, friendship moments, news-delivered-gently, beats between major scenes. Lighting heavily situational by time of day.

### 14. intercut_phone_2p

Two characters on a phone call shown via intercutting. This is structurally a _pair_ of templates that share a binding contract — `phone_caller_a` and `phone_caller_b` — rendered with mirrored angles so the cuts read as conversational. Each location independently has master, MCU, CU, and detail-of-phone. The matcher binds both halves simultaneously. Critical for any film with significant phone dialogue; used heavily in thrillers, family drama, and any narrative with geographic separation.

### 15. hospital_room_3p

Patient + visitor + clinician. Three-character version of `bedside_visitor` with specific medical staging. Coverage: master with all three, 2-shot pairs (patient-visitor, patient-clinician, visitor-clinician), individual MCUs, the "clinician delivering news" framing where the camera favors the patient's reaction. Lighting is the cool/clinical signature of medical settings. Common for diagnosis scenes, end-of-life consultations, and any narrative with medical stakes.

### 16. interview_table_2p

Two characters across a small table, slightly closer than restaurant geometry, often with documents, a recording device, or a desk lamp between them. Distinct from `office_desk_2p` (no power-asymmetric desk) and from `restaurant_2p_table` (more transactional, less social). Used for: journalist interviews, therapy intake, casting auditions, talking-head explanatory formats. Coverage emphasizes both characters at near-equal weight (no authority gradient). Lighting is typically flat and clear (documentary register) or hard-shadowed (interrogation register) depending on scene intent.

### 17. monologue_solo_outdoor

Variant of `monologue_solo` set outdoors, with environmental context as part of the staging. Significantly different lighting (full natural daylight, golden hour, blue hour, overcast) and camera options (longer lenses for compression, environment behind subject as context). Critical for the historical-parallels format where outdoor narration over landscape is a recurring beat.

### 18. bedside_intimate

Both characters in bed together — pillow talk, post-conflict reconciliation, dawn conversation. Distinct geometry from `bedside_visitor`: both characters at similar eye-level, often facing each other on side, intimate proximity. Coverage: master from foot of bed, profile 2-shot from side, MCU pair (each character looking at the other), CUs, the "looking at the ceiling together" 2-shot from above. Lighting almost always single-source soft (lamp, window, fire). Highly intimate register.

---

## Tier 3: Deferred Catalog (v3)

These archetypes require infrastructure not yet in the pipeline. Listed here so they're not forgotten and so the v1 architecture isn't blocked from extending toward them.

### 19. walking_corridor_2p

Walk-and-talk, shoulder-to-shoulder, moving. **Requires animated camera support.** A static-camera template gives nothing the still archetypes don't. When the renderer supports multi-frame coverage with dolly/steadicam paths, this becomes a critical archetype — walk-and-talks are a defining staging pattern of modern dramatic film and television (West Wing, ER, Sorkin-style dialogue throughout). Coverage would include tracking 2-shot, tracking individual MCUs, locked-off arrival/departure framings, and reaction inserts that hold while the characters move through frame.

### 20. crowd_protagonist

Single protagonist within a crowd of background characters. **Requires background actor systems.** The dramatic point is the _crowd_, which means non-trivial population of the scene with bodies that read as crowd-not-cast. Coverage emphasizes the protagonist's isolation in crowd, the crowd surrounding the protagonist, and the protagonist's perception of the crowd. Without background actor infrastructure, the archetype is incoherent.

### 21. lecture_hall_speaker

One speaker addressing an implicit or explicit audience. **Requires multi-frame audience reaction support and lighting for spaces fundamentally larger than the v1 archetypes.** Coverage includes speaker singles, audience reaction shots (selectively populated), wide-of-room masters, and speaker-from-audience POV. The one-to-many dramatic geometry is genuinely different from the one-to-one and small-group archetypes.

### 22. courtroom_witness_stand

Witness, lawyer, judge in standard courtroom geometry. **Requires the same multi-character / audience infrastructure as `lecture_hall_speaker`** plus period and procedural specificity. Major dramatic archetype — courtroom scenes are highly conventionalized and benefit enormously from a template — but the infrastructure cost is high.

### 23. period_formal_table_4p_plus

Formal historical dining (Victorian, Edwardian, Renaissance, Roman couch). **Requires period-specific staging conventions** that diverge significantly from `table_seated_3_to_6p` — head-of-table hierarchy, asymmetric seating distance, footman / servant positioning, specific lighting (candelabra, fire). High value for the historical-parallels format. Distinct enough from modern dining to deserve its own template once the pipeline can support period-specific lighting and prop variation.

### 24. group_around_object

Cluster of 3–6 characters around a shared focal object (table with a map, a body on a slab, a model, a piece of evidence). **Requires multi-character support beyond v1's pair-focused conventions** plus a first-class "shared focus" camera convention (the object is the actual subject; the characters are reaction). Coverage includes wide of group + object, individual reaction shots, the object insert as central focus, and over-shoulder shots from various group members toward the object. Used heavily for investigation, military planning, autopsy, and reveal scenes.

---

## Catalog Statistics

| Tier        | Count | Authoring effort estimate                                   |
| ----------- | ----- | ----------------------------------------------------------- |
| Tier 1 (v1) | 8     | ~40 hours total (5 hours per template avg)                  |
| Tier 2 (v2) | 10    | ~50 hours total                                             |
| Tier 3 (v3) | 6     | Blocked on infrastructure; estimate after dependencies land |

**Estimated v1 coverage of dramatic two-and-three-person scenes:** approximately 70%. Remaining 30% falls to v2 expansion or per-script fallback (legacy generator with warnings).

**Estimated v1 + v2 coverage:** approximately 90% of dramatic scenes excluding crowd, courtroom, and period formal patterns.

**Coverage gaps acknowledged for the historical-parallels YouTube format specifically:** period formal dining, throne-room / court audience scenes, battlefield staging, religious / temple settings, agricultural / workshop settings. These are deferred to a "historical settings expansion" pass once Tier 1 and Tier 2 are stable; in the interim, contemporary dramatic archetypes can be re-dressed as historical equivalents (restaurant becomes tavern, office becomes throne room) with set-dressing and prop changes only.
