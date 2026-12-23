import { describe, it, expect, vi } from 'vitest';
import { RateLimiter } from '../src/utils/rate-limiter';

describe('RateLimiter', () => {
  it('should enforce a delay between executions', async () => {
    const rateLimiter = new RateLimiter({ requestDelay: 100 });
    const mockFn = vi.fn().mockResolvedValue('success');

    const startTime = Date.now();
    await rateLimiter.executeWithRateLimit(mockFn);
    await rateLimiter.executeWithRateLimit(mockFn);
    const duration = Date.now() - startTime;

    expect(mockFn).toHaveBeenCalledTimes(2);
    expect(duration).toBeGreaterThanOrEqual(95); // Account for small timer variance
  });

  it('should retry on failure with exponential backoff', async () => {
    const rateLimiter = new RateLimiter({ 
      maxRetries: 2, 
      baseRetryDelay: 10,
      maxRetryDelay: 100 
    });
    
    let calls = 0;
    const mockFn = vi.fn().mockImplementation(async () => {
      calls++;
      if (calls < 3) throw new Error('Temp failure');
      return 'success';
    });

    const result = await rateLimiter.executeWithRateLimit(mockFn);
    
    expect(result).toBe('success');
    expect(calls).toBe(3);
  });

  it('should throw error after max retries exhausted', async () => {
    const rateLimiter = new RateLimiter({ 
      maxRetries: 1, 
      baseRetryDelay: 10 
    });
    
    let calls = 0;
    const mockFn = vi.fn().mockImplementation(async () => {
      calls++;
      throw new Error('Permanent failure');
    });

    await expect(rateLimiter.executeWithRateLimit(mockFn)).rejects.toThrow('Permanent failure');
    expect(calls).toBe(2); // Initial + 1 retry
  });
});
