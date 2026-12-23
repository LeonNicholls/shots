## Meta-lesson: anchor to the world, not to constants

Almost every fix in this session followed the same pattern: replace a hardcoded constant (`EYE_HEIGHT`, `SEAT_Z`, `ACTOR_VISITOR_Y`, `DASHBOARD_Y - 0.30`) with a queried value (`snap_world(actor, "eye")`, `seat_world.z - hip.z`, `actor_y + CU_DISTANCE`). The constants were always _roughly_ right and _specifically_ wrong in ways that broke cinematography.

The principle: **for any geometry that depends on where another thing actually is, query that thing instead of estimating it.** Estimates work for room-scale measurements (room dimensions, lighting positions, prop placements on walls). Estimates break for actor-relative measurements (eye targets, hip placement on furniture, camera-to-subject distances). Use the snap system aggressively for anything in the second category.

## Hard rules to follow before authoring a new archetype

**1. Query, don't guess, for these specifically:**

- Actor eye position (camera targets for CU, MCU, OTS, POV)
- Actor hip position (placing on furniture)
- Furniture seat position (actor placement)
- Anchor points on assets where another thing has to land

If the snap doesn't exist on the asset, that's the bug to fix — at the asset level, not by adding more constants in code.

**2. Camera positions must be subject-relative, not room-relative.**
The `DASHBOARD_Y - 0.30` car CU bug is the canonical example: any time the formula has the camera position derived from a room midpoint, the camera-to-subject distance becomes a function of where the subject is, which means framing changes unpredictably across asset variations. Always: `subject_y + CU_DISTANCE`, never `room_midpoint - some_offset`.

**3. Verify lens-distance physics before locking a CU.**
The 85mm-in-tight-spaces bug repeated multiple times. Before specifying a CU lens, sanity-check: at the available camera-to-subject distance, does the frame actually contain a head? Cheat sheet:

| Subject distance | Lens for face CU | Lens for face MCU |
| ---------------- | ---------------- | ----------------- |
| < 0.7m           | 35mm             | 28mm or wider     |
| 0.7–1.0m         | 50mm             | 35mm              |
| 1.0–1.5m         | 85mm             | 50mm              |
| > 1.5m           | 85mm+            | 50–85mm           |

If the archetype is a tight space (car, phone booth, elevator, bathroom, closet), CU lens is **never** 85mm. If it's a normal room with actors >1.4m apart, 85mm is fine.

**4. Verify yaw conventions on every asset placement.**
Yaw bugs happened multiple times (visitor facing wrong way, fridge into wall, chair away from bed). Convention: yaw=0 → +Y, yaw=90 → -X, yaw=180 → -Y, yaw=270 → +X. **Before placing any directional asset (chair, fridge, monitor, door), explicitly compute which direction it should face, derive the yaw, and add a comment** explaining the choice. Then sanity-check with: "is the thing the asset shows facing toward the room/character/desk?"

## OTS-specific lessons

**5. Standing vs seated SHOULDER_DROP is different.**
`SHOULDER_DROP = 0.18` came from standing-actor convention. For seated actors with shorter eye-to-shoulder distances and tighter OTS distances (~0.6m vs ~1.0m), this is too aggressive. Default for seated: `0.05`. Better: parameterize by posture, or compute from the asset (eye snap minus shoulder snap, if shoulders are snapped).

**6. OTS lens budget: head + shoulder is 0.33m of vertical content.**
At 0.6m foreground distance, the lens must give ≥0.33m vertical extent. 50mm = 0.29m (won't fit). 35mm = 0.41m (fits). For close-quartered seated archetypes, OTS is **35mm**, not 50mm.

**7. OTS dirty MCU and OTS overlap dangerously.**
In several archetypes the dirty MCU positions ended up 5cm from the OTS positions in 3D space, with same lens — same shot, different name. If you keep both, differentiate by **lens** (dirty MCU 85mm vs OTS 50mm) so the shot taxonomy is meaningful. Otherwise consolidate.

## Authoring discipline

**8. Build the archetype assuming the constants are placeholders.**
Author the file with `EYE_HEIGHT`, `SEAT_Z`, etc. as constants — but treat them as _fallbacks for proxies and asset-loading failures_, not as the source of truth. Wide-shot and lighting positions can use them; close-up cameras and actor placements query.

**9. Test with the minimum viable asset.**
The visual iteration loop revealed every bug, but each iteration cost a regen + screenshot review. Heuristic: before regenerating, mentally walk three test scenarios:

- **The asset's eye snap is at the constant** (everything works — the trivial case)
- **The asset's eye snap is 10cm above the constant** (does the camera still frame correctly? if not, find why)
- **The asset's eye snap is 10cm below the constant** (same)

The bugs always showed up under scenarios 2 and 3. Authoring with explicit awareness of those scenarios catches problems pre-regen.

**10. The chair-base alignment bug was an asset bug, not a code bug.**
Worth distinguishing categories of failure. If a constant is wrong, fix code. If snap points are wrong or absent, fix asset. If the asset's sub-parts have inconsistent transforms, fix asset. Don't try to compensate for asset-level bugs in archetype code — the workaround propagates everywhere.

## Promoting patterns to the kit

The recurring fixes suggest a kit refactor that would prevent the issues from recurring:

**11. `add_cu_pair` should accept actor objects, not IDs.**
Internally it'd call `snap_world(actor, "eye")` for both target Z and camera Z. Removes the boilerplate of "query eye → set EYE_Z_A → pass to add_cu_pair" from every archetype, and means future archetypes can't forget the query.

**12. `add_ots_pair` should accept actor objects + posture.**
Posture (`standing` vs `seated`) determines `SHOULDER_DROP` (0.18 vs 0.05). Distance to foreground actor + the available shooting distance determines lens choice (35mm vs 50mm vs 85mm). All this can be computed inside the helper from actor objects + a small posture enum.

**13. `place_seated_on_furniture` should be the default for seated actors.**
Right now it's optional. The archetypes that didn't use it (office_desk_2p originally) had the "actor too far forward" bug. The archetypes that did use it (bar, car after fix, bedside after fix) didn't have that bug. Make it the standard pattern.

If you do these three kit refactors before authoring Tier 2, the entire class of "constants drift from asset reality" bugs disappears — and you spend the iteration budget on shots that matter (composition, lighting, story-relevant positioning) rather than re-deriving "the head should be in frame."

## Order of operations for next archetype

Concretely, the workflow that would have prevented most of this session:

1. Author the geometry layer (room, fixed props, hero prop). Verify yaws explicitly.
2. Place chairs/furniture; query their seat snaps.
3. Place actors using `place_seated_on_furniture`; capture returned eye world positions.
4. Author cameras using **eye world positions** (not constants) for any tight framing. Use constants only for wide shots.
5. Sanity-check lens choice against camera-to-subject distance using the cheat sheet above.
6. Run the test harness.
7. Regenerate visually. The visual pass should now be checking _composition and storytelling_ (does this OTS feel like a confrontation? does this CU isolate the right beat?), not mechanical correctness.

## Iteration & Archetype Lessons (Batch 2)

Looking back at the iterations, the same problems kept recurring across different archetypes. If I were briefing the next-batch version of myself:

### 1. OTS placement: behind AND outboard, not centered on shoulder
This was the most frequent failure mode (bathroom_mirror, stairwell). The intuitive "camera 0.30m directly behind shoulder at same X" position has two compounding problems: the camera-to-target line passes through the foreground actor's torso, AND the shoulder cylinder fills the frame because it's so close.

Working baseline I converged on:
- **0.50m behind** the shoulder (in actor's back direction)
- **0.18m up** (above shoulder z=1.53)
- **0.24m outboard** laterally (away from target side)

At 70mm lens, this puts the shoulder at ~87% of frame half-width — visible at edge as foreground occlusion, not centered.

**Recommendation: extract this as `_camera_kit.ots_camera_for(actor_pos, target_pos, ...)`.** I've redone this math four times now. The helper would also force me to think about facing direction explicitly rather than hardcoding shoulder world positions per archetype.

### 2. Foreground depth math, not target depth math
Frame vertical extent = `distance × 20.25 / lens` — but only at the depth where you're computing it. At closer depths, the frame is *narrower*. A subject at depth 0.6m fits in a much smaller frame than at the target's 1.5m.

This caused: public_transport profile_window (head clipped), couple_in_bed overhead (heads at z=0.79 closer than bodies at z=0.65, narrower frame at head depth), couple_in_bed bedroom MCU.

**Rule: for any shot with foreground + background subjects, run the frame extent calculation at the CLOSEST subject's depth and verify the foreground subject fits.**

### 3. Render engine ≠ viewport
`backface_culling=True` is viewport-only in Cycles. Walls outside the camera's room block render rays even when invisible in viewport. Any "outside the room" camera needs explicit `hide=["Wall_X:render+shadow"]`. Lights placed outside walls are blocked too — they belong inside the room volume.

This came up late but will hit every interior archetype with profile-from-outside coverage.

### 4. Build with margins, not at the geometric edge
Almost every iteration was because something just-barely-fit, then didn't:
- Comforter top at z=0.78, body top at z=0.77 (0.01m margin → barely covers)
- Camera-to-target line at x=-0.270, body+arm at x=-0.255 (0.015m margin → just clears)
- Head top at z=1.48, ceiling at 1.40 (negative margin → clips)

When the math says "clears by 0.02m," push to 0.10m. Cheap to widen, expensive to re-render.

### 5. Posture-aware ceiling math
| Posture | head_top_world (when origin at floor) |
|---|---|
| standing | floor_z + 1.91 |
| seated on z=z_cushion | z_cushion + 0.96 |
| lying_supine on z=z_surface | z_surface + 0.38 |

Add 10-15cm safety. backseat_passengers had ceiling at 1.40 with character_seated bench at 0.45 → head at 1.48, clip. The fix was trivial; the failure to think about it was the issue.

### 6. Camera orientation conventions
`look_at` uses `to_track_quat("-Z", "Y")` which makes "+Y world = up in frame." For overhead cameras shooting characters with head at -Y, this puts heads at frame *bottom*. The fix is `rotation_euler.z += math.pi` after `make_camera`. Any top-down or rotated camera needs this orientation check.

## Concrete preflight checklist

Before shipping a new archetype, mentally walk this:

1. **Ceiling check:** for each actor, `head_top_world < ceiling_z - 0.10`?
2. **OTS line-of-sight:** for each OTS camera, does the camera-to-target ray clear the foreground actor's body+arm at body depth (with 0.05m margin)?
3. **Outside-room cameras:** any camera outside any wall has `hide` listing the obstructing wall(s).
4. **Lights:** all light positions inside the room volume (or right at wall surface for window effect).
5. **Top-down/rotated cameras:** verify "up in frame" matches intent.
6. **Foreground frame extent:** at closest subject's depth, frame extent > that subject's apparent size.
7. **Margins:** any geometric clearance < 0.05m, push to 0.10m.

## The meta-lesson

Almost every archetype needed at least one render-time fix. That's not a failure pattern — it's the workflow. The renders are ground truth; my mental model is approximate. The most efficient version of the next batch front-loads the analytical work (especially #2 — foreground depth) and builds with margins, but still expects ~one iteration per archetype.

The two structural fixes that would compound across batches: extract `ots_camera_for` into the camera kit (kills lesson #1 forever), and add a brief "render-time gotchas" doc comment to the camera kit covering #3 and #6 (so future-Claude doesn't relearn them).
