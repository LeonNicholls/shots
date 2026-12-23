import type {
  DecisionAnswer,
  DecisionEvaluateOptions,
  DecisionEvaluationResult,
  DecisionInputContent,
  DecisionQuestion,
  DecisionUsage,
} from "./gemini-decision-provider";

export type {
  DecisionAnswer,
  DecisionChoiceAnswer,
  DecisionEvaluateOptions,
  DecisionEvaluationResult,
  DecisionInputContent,
  DecisionNoulAnswer,
  DecisionQuestion,
  DecisionScoreAnswer,
  DecisionUsage,
} from "./gemini-decision-provider";

export {
  buildImageBlock,
  buildTextBlock,
  buildVideoBlock,
  isDecisionGateEnabled,
} from "./gemini-decision-provider";

export interface DecisionProvider {
  isAvailable(): boolean;
  supportsVision(): boolean;
  getModel(): string;
  getLastUsage?(): DecisionUsage | undefined;
  evaluate(
    input: string | DecisionInputContent | DecisionInputContent[],
    questions: Record<string, DecisionQuestion>,
    options?: DecisionEvaluateOptions,
  ): Promise<DecisionEvaluationResult>;
}
