import { describe, it, expect } from 'vitest';
import { ApiError } from '../api/client';

describe('ApiError and production URL checks', () => {
  it('parses structured error envelope', () => {
    const err = ApiError.fromResponse(
      {
        error: {
          code: 'REPO_NOT_FOUND',
          message: 'Repository not found',
          hint: 'Index it first',
          request_id: 'abc123',
        },
      },
      404,
      'header-id'
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe('REPO_NOT_FOUND');
    expect(err.message).toBe('Repository not found');
    expect(err.hint).toBe('Index it first');
    expect(err.requestId).toBe('abc123');
    expect(err.status).toBe(404);
  });

  it('maps fetch failure to NETWORK with waking hint', () => {
    const err = ApiError.network(new TypeError('Failed to fetch'));
    expect(err.code).toBe('NETWORK');
    expect(err.hint).toContain('waking up');
  });

  it('detects localhost-in-production banner condition', () => {
    const check = (isProd, url) => Boolean(isProd && url.includes('localhost'));
    expect(check(true, 'http://localhost:8000')).toBe(true);
    expect(check(true, 'https://repoask.onrender.com')).toBe(false);
    expect(check(false, 'http://localhost:8000')).toBe(false);
  });
});

