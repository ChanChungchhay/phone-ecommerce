import { describe, expect, it } from 'vitest';
import { ApiError, cookieValue, errorText, isCsrfFailure } from './api';

describe('errorText', () => {
  it('joins field errors from the existing API responses', () => {
    expect(errorText({ quantity: ['Only 2 available.'], detail: 'Check the bag.' })).toBe('Only 2 available. Check the bag.');
  });
  it('shows the message and request ID of a problem response, not its metadata', () => {
    const problem = { type: 'about:blank', title: 'Server error', status: 500, code: 'SERVER_ERROR', detail: 'The server could not complete the request.', request_id: 'abc123' };
    expect(errorText(problem)).toBe('The server could not complete the request. (abc123)');
  });
  it('falls back to a generic message when the body is empty', () => {
    expect(new ApiError(500, undefined).message).toBe('The request could not be completed.');
    expect(new ApiError(403, undefined).message).toBe('Access denied.');
  });
});

describe('cookieValue', () => {
  it('reads one cookie by exact name', () => {
    const cookies = 'theme=dark; xcsrftoken=wrong; csrftoken=abc%3D123; other=1';
    expect(cookieValue('csrftoken', cookies)).toBe('abc=123');
    expect(cookieValue('missing', cookies)).toBe('');
    expect(cookieValue('csrftoken', '')).toBe('');
  });
});

describe('isCsrfFailure', () => {
  it('recognises the server CSRF rejection only', () => {
    expect(isCsrfFailure(403, { detail: 'CSRF Failed: CSRF token missing.' })).toBe(true);
    expect(isCsrfFailure(403, { detail: 'You do not have permission to perform this action.' })).toBe(false);
    expect(isCsrfFailure(401, { detail: 'CSRF Failed: CSRF token missing.' })).toBe(false);
    expect(isCsrfFailure(403, undefined)).toBe(false);
  });
});
