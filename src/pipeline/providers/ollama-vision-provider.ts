import { VisionProvider } from '../../types/providers';
import {
  createOllamaClient,
  extractJsonPayload,
  isOllamaLevelThinkModel,
  isThinkLevelRequiredError,
  isThinkUnsupportedError,
  resolveLocalOllamaNumCtx,
  retryOllamaOperation,
} from './ollama-client';

/**
 * Image validation provider using local Ollama vision models (e.g., moondream, gemma, llama3.2-vision).
 */
export class OllamaVisionProvider implements VisionProvider {
  private noThinkModels = new Set<string>();
  private levelThinkModels = new Set<string>();

  /**
   * @param model Name of the local model to use (default: qwen4:35b-a3b-q4_K_M).
   */
  constructor(private model: string = 'qwen4:35b-a3b-q4_K_M') { }

  /**
   * Validates if a generated image matches a cinematic prompt.
   * @param image The generated image buffer.
   * @param prompt The cinematic prompt that was used.
   * @param options Optional labeled reference images for context during validation.
   * @returns A promise that resolves to a validation result.
   */
  async validateImage(image: Buffer, prompt: string, options?: { labeledImages?: Record<string, Buffer> }): Promise<{
    success: boolean;
    reason: string;
    confidence: number;
  }> {
    const base64Image = image.toString('base64');
    const images: string[] = [];

    let referenceText = "";
    if (options?.labeledImages) {
      for (const [label, buffer] of Object.entries(options.labeledImages)) {
        referenceText += `REFERENCE ${label.toUpperCase()}: (Attached as image ${images.length + 1})\n`;
        images.push(buffer.toString('base64'));
      }
    }

    // Add the generated image as the last one
    images.push(base64Image);

    const systemInstruction = `You are a professional film production QA specialist. 
      Your task is to analyze the provided production frame (the LAST image provided) and compare it to the target cinematic prompt and any provided REFERENCE images.
      
      CRITICAL RULES:
      - If the prompt specifies "STRICT REQUIREMENT: The [background/character/prop/blocking] MUST match the provided REFERENCE [X] exactly", you MUST compare the LAST image against the corresponding reference image.
      - **BLOCKING ANALYSIS:** The REFERENCE BLOCKING_DIAGRAM and REFERENCE GLOBAL_SCENE_SETUP are technical top-down maps. The triangle/frustum (if present) represents the camera's FOV. You MUST verify that the spatial layout and actors' positions match this diagram. If no camera frustum is shown (e.g. in GLOBAL_SCENE_SETUP), just verify the general spatial layout.
      - **ESTABLISHING WIDE SHOTS:** If the prompt asks for an "establishing wide master shot", the characters should be relatively small in the frame to show the environment. Do NOT fail the QA for character facial details if the shot correctly depicts a wide view of the room and the wardrobe/build match.
      - If there's a discrepancy in appearance, placement, or style compared to the references (unless it's an establishing shot where details are hard to see), you MUST fail the QA.
      - You MUST respond in STRICT JSON format with the following keys:
      - "success": (boolean) true if the image captures the core elements and matches ALL strict reference requirements.
      - "reason": (string) a brief explanation of why it passed or failed.
      - "confidence": (number) 0.0 to 1.0 indicating your certainty.`;

    const userMessage = `${referenceText}
      Target Cinematic Prompt: "${prompt}"
      Target Production Frame: (Attached as the LAST image)
      
      Please analyze the production frame and provide your QA report in JSON format.`;

    try {
      const { client, wireModel, isDirectCloud } = createOllamaClient(this.model);
      const numCtx = isDirectCloud ? undefined : resolveLocalOllamaNumCtx();
      let thinkValue: boolean | 'low' | undefined = this.noThinkModels.has(wireModel)
        ? undefined
        : isOllamaLevelThinkModel(wireModel) || this.levelThinkModels.has(wireModel)
          ? 'low'
          : false;
      let thinkAdjustments = 0;

      const response: any = await retryOllamaOperation(
        async () => {
          while (true) {
            const payload: Record<string, unknown> = {
              model: wireModel,
              messages: [
                {
                  role: 'system',
                  content: systemInstruction
                },
                {
                  role: 'user',
                  content: userMessage,
                  images: images
                }
              ],
              format: 'json',
              ...(thinkValue !== undefined ? { think: thinkValue } : {}),
              ...(numCtx !== undefined ? { options: { num_ctx: numCtx } } : {}),
              ...(!isDirectCloud ? { keep_alive: process.env.OLLAMA_KEEP_ALIVE ?? '5m' } : {}),
            };
            try {
              return await client.chat(payload as any);
            } catch (err) {
              if (
                thinkValue !== undefined &&
                thinkAdjustments < 2 &&
                isThinkUnsupportedError(err)
              ) {
                thinkAdjustments++;
                if (thinkValue === false && isThinkLevelRequiredError(err, wireModel)) {
                  thinkValue = 'low';
                  this.levelThinkModels.add(wireModel);
                } else {
                  thinkValue = undefined;
                  this.noThinkModels.add(wireModel);
                }
                continue;
              }
              throw err;
            }
          }
        },
        { label: `ollama-vision:${this.model}` }
      );

      const content = extractJsonPayload(response.message?.content || '');

      try {
        const result = JSON.parse(content);

        return {
          success: result.success ?? false,
          reason: result.reason ?? 'No reason provided by model.',
          confidence: result.confidence ?? 0.5
        };
      } catch (parseError) {
        console.warn('⚠️ Failed to parse vision QA response as JSON:', content);
        return {
          success: false,
          reason: `Failed to parse vision QA report. Raw: ${content}...`,
          confidence: 0.1
        };
      }
    } catch (error) {
      console.error('❌ Vision QA failed (Ollama):', error);
      return {
        success: false,
        reason: `Vision QA Error: ${error instanceof Error ? error.message : String(error)}`,
        confidence: 0
      };
    }
  }
}
