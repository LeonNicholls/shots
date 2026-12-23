# Freezing a Mixamo Animation Frame into a Static Pose (Blender)

Goal: take a MakeHuman model driven by a Mixamo animation and save one frame of the
animation as a permanent static pose in its own .blend file.

## Step 1 — Find where the animation actually lives

The Action Editor only shows the action of the **active object**. Mixamo FBX imports
create an armature literally named `Armature`, which may be separate from your
character's rig (e.g. `Human.rig`). If the Action Editor looks empty:

1. In the Outliner, click the Mixamo `Armature` to make it the active object
   (unhide it with the eye icon if needed). The action should now appear in the
   Action Editor.
2. Alternatively, click the browse dropdown to the left of the "New" button in the
   Action Editor header — it lists every action in the file (e.g. `mixamo.com|Layer0`)
   regardless of assignment.
3. If the action was "stashed," it lives in an NLA strip and the Action Editor shows
   empty. Open the NLA Editor to check; Tab enters tweak mode on a strip, or drag the
   action back into the active slot.

Quick diagnostic: press spacebar. If the character moves but the Action Editor is
blank, the animation is reaching the rig via the NLA or via constraints from the
other armature.

## Step 2 — Go to the frame you want

Scrub the timeline to the exact frame of the pose you want to keep.

## Step 3 — Freeze the pose into the rig

1. Select the character's rig and enter **Pose Mode**.
2. Press **A** to select all bones.
3. Run **Pose ▸ Apply ▸ Apply Visual Transform to Pose**.

This copies the animated (or constraint-driven) transforms into the bones' actual
pose channels, so the pose exists independently of the animation data.

## Step 4 — Remove the animation source

Depending on your setup, do one of the following:

- **Action assigned directly to the rig:** in the Dope Sheet ▸ Action Editor, click
  the **X** next to the action name to unlink it. (Also possible from
  Object Properties ▸ Animation, or by deleting the Animation data in the Outliner's
  Blender File view.) If the action has a fake-user shield enabled and you want it
  gone from the file entirely, disable that too, or it will be saved with the .blend.
- **Animation driven by a second (Mixamo) armature via bone constraints:** because
  Step 3 already baked the constraint-driven result into the pose, you can now remove
  the constraints (select all bones ▸ Pose ▸ Constraints ▸ Clear Pose Constraints) or
  simply delete the Mixamo `Armature` object.

The character stays frozen in the chosen pose instead of snapping back to rest.

## Step 5 — Save

**File ▸ Save As** a new .blend so the animated original is preserved.

## Optional variations

- **Make this the rest pose** (for re-rigging/retargeting): Pose ▸ Apply ▸
  **Apply Pose as Rest Pose** — but first apply the Armature modifier on the mesh
  (keeping a duplicate if needed), or the mesh will double-deform.
- **Frozen static mesh with no rig** (set dressing, export, sculpting): at the chosen
  frame, select the mesh and apply the Armature modifier, or use
  Object ▸ Convert ▸ Mesh. This bakes the deformation into the geometry.