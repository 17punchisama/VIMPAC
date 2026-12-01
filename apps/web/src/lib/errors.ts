import { ApiError } from '../api/client';

export const FORBIDDEN_ORIGIN_TEXT =
  'The device rejected this request because the address you opened this page from is not on its allowed list. Open the page from the address your administrator configured and try again.';

/** English text for the login screen. 401 = wrong credentials (or backoff wait); 429 = per-IP rate limit. */
export function loginErrorMessage(err: unknown): string {
  if (!(err instanceof ApiError)) return 'Sign-in failed';
  if (err.kind === 'network') return 'Cannot reach the device. Check the connection and try again.';
  if (err.status === 401) return 'Wrong username or password. After several failed attempts you may have to wait before trying again.';
  if (err.status === 429) {
    const s = err.retryAfterSec;
    return s !== undefined
      ? `Too many sign-in attempts. Wait ${s} seconds and try again.`
      : 'Too many sign-in attempts. Wait a moment and try again.';
  }
  if (err.status === 403 && err.code === 'forbidden_origin') return FORBIDDEN_ORIGIN_TEXT;
  return err.message;
}
