import { ApiError, type ApiErrorBody } from './errors';

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
let onExpired: () => void = () => {};

export const setToken = (token: string | null) => { accessToken = token; };
export const setSessionExpiredHandler = (handler: () => void) => { onExpired = handler; };

async function refresh(): Promise<boolean> {
  const res = await fetch('/api/v1/auth/refresh', { method: 'POST', credentials: 'include' })
    .catch(() => { throw new ApiError(0, fallback); });
  // 401 and 403 mean "no session". Anything else is temporary and must not sign the user out.
  if (res.status === 401 || res.status === 403) return false;
  if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => fallback));
  const body: { access_token: string } = await res.json();
  setToken(body.access_token);
  return true;
}

/** One shared in-flight refresh for every caller. */
export function restoreSession(): Promise<boolean> {
  refreshing ??= refresh().finally(() => { refreshing = null; });
  return refreshing;
}

const fallback: ApiErrorBody = { code: 'NETWORK', message: 'Request failed', correlation_id: '' };

export async function api<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
  if (init.body) headers.set('Content-Type', 'application/json');
  const res = await fetch(`/api/v1${path}`, { ...init, headers, credentials: 'include' })
    .catch(() => { throw new ApiError(0, fallback); });
  if (res.status === 401 && retry && !path.startsWith('/auth/')) {
    if (await restoreSession()) return api<T>(path, init, false);
    setToken(null);
    onExpired();
  }
  if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => fallback));
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}
