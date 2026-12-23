# Fix Wide Shot Validation and Generation

## Objective
The image model (Gemini 3.1 Flash Image) is generating close-ups for the establishing wide shot because it is being fed character reference images. When specific faces are provided, the model biases heavily towards rendering them clearly, overriding the "establishing wide shot" prompt requirement. We need to prevent this bias.

## Key Files
- `src/pipeline/providers/gemini-image-provider.ts`

## Proposed Solution
We will delay the injection of `CHARACTER_[ID]` and `PROP_[ID]` reference images into the Gemini prompt until `i === 1` (the second shot). By doing this:
1. The `wide_master` shot (i=0) will only receive the `GLOBAL_SCENE_SETUP` top-down map, allowing it to fully focus on the environment and generate a true establishing shot.
2. The subsequent shots (i >= 1) will receive the character and prop references to maintain strict identity and continuity for the rest of the scene.

## Implementation Steps
1. Modify `generateSceneShots` in `GeminiImageProvider`.
2. For `i === 0`, filter out any labeled images containing `CHARACTER` or `PROP`.
3. For `i === 1`, inject the previously excluded `CHARACTER` and `PROP` labeled images so they enter the chat history for all remaining shots.

## Verification
- Re-run the `cli.ts` command and verify that the `wide_master` shot successfully generates as a wide shot and passes validation.