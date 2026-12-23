export interface RateLimitConfig {
  requestDelay: number;      // ms between requests
  baseRetryDelay: number;    // starting ms for retry
  maxRetryDelay: number;     // max ms for retry
  maxRetries: number;        // max retry attempts
}

export const DEFAULT_RATE_LIMITS: RateLimitConfig = {
  requestDelay: 2000,
  baseRetryDelay: 2000,
  maxRetryDelay: 15000,
  maxRetries: 1
};

/**
 * Utility to enforce rate limits and handle retries for AI requests.
 */
export class RateLimiter {
  private lastRequestTime = 0;
  private config: RateLimitConfig;

  constructor(config: Partial<RateLimitConfig> = {}) {
    this.config = { ...DEFAULT_RATE_LIMITS, ...config };
  }

  /**
   * Executes a function within rate limit constraints and with retries.
   */
  async executeWithRateLimit<T>(fn: () => Promise<T>): Promise<T> {
    await this.waitIfNeeded();

    let lastError: any;
    for (let attempt = 0; attempt <= this.config.maxRetries; attempt++) {
      try {
        if (attempt > 0) {
          const delay = Math.min(
            this.config.baseRetryDelay * Math.pow(2, attempt - 1),
            this.config.maxRetryDelay
          );
          console.log(`  🔄 Retrying (attempt ${attempt}/${this.config.maxRetries}) after ${delay}ms...`);
          await new Promise(resolve => setTimeout(resolve, delay));
        }

        this.lastRequestTime = Date.now();
        return await fn();
      } catch (error) {
        lastError = error;
        console.warn(`  ⚠️ Attempt ${attempt + 1} failed: ${error instanceof Error ? error.message : String(error)}`);
        
        // MaxTokensError is deterministic — retrying the same input will hit the same limit.
        // Break immediately so the caller can take recovery action (e.g., batch splitting).
        if (error instanceof Error && error.name === 'MaxTokensError') {
          break;
        }
      }
    }

    throw lastError;
  }

  private async waitIfNeeded(): Promise<void> {
    const now = Date.now();
    const elapsed = now - this.lastRequestTime;
    const remaining = this.config.requestDelay - elapsed;

    if (remaining > 0) {
      // console.log(`  ⏳ Waiting ${remaining}ms for rate limit...`);
      await new Promise(resolve => setTimeout(resolve, remaining));
    }
  }
}
