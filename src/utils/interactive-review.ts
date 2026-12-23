import readline from 'node:readline/promises';

export interface StepReviewInfo {
  stepIndex: number;
  totalSteps?: number;
  stepTitle: string;
  imagePath: string;
  imageBuffer?: Buffer;
}

export type StepReviewDecision = 'accept' | 'retry' | 'abort';

/**
 * Prompts the user in the terminal to inspect the generated step image.
 * The user can accept the image (default / 'y'), request a retry ('r'),
 * or abort styling ('q').
 */
export async function promptStepReview(stepInfo: StepReviewInfo): Promise<StepReviewDecision> {
  // If non-interactive environment (e.g. automated tests or no TTY), default to accept
  if (!process.stdin.isTTY && process.env.NODE_ENV === 'test') {
    return 'accept';
  }

  const rl = readline.createInterface({
    input: process.stdin,
    output: process.stdout,
  });

  try {
    console.log(`\n🔍 [Interactive Review] Step ${stepInfo.stepIndex}: ${stepInfo.stepTitle}`);
    console.log(`   📁 Generated image: ${stepInfo.imagePath}`);

    while (true) {
      const answer = (
        await rl.question(`   👉 Accept this image? [Y]es (default) / [r]etry / [q]uit: `)
      )
        .trim()
        .toLowerCase();

      if (answer === '' || answer === 'y' || answer === 'yes') {
        console.log(`   ✅ Step ${stepInfo.stepIndex} accepted.`);
        return 'accept';
      }
      if (answer === 'r' || answer === 'retry' || answer === 'n' || answer === 'no') {
        console.log(`   🔄 Retrying Step ${stepInfo.stepIndex}...`);
        return 'retry';
      }
      if (answer === 'q' || answer === 'quit' || answer === 'abort' || answer === 'exit') {
        console.log(`   🛑 Styling aborted by user.`);
        return 'abort';
      }
      console.log(`   ⚠️ Please enter 'y' to accept, 'r' to retry, or 'q' to quit.`);
    }
  } finally {
    rl.close();
  }
}
