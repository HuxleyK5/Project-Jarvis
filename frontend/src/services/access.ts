export interface Device { id: string; name: string; status: string; expires?: number; created?: number; last_seen?: number }
export interface Session { configured: boolean; authenticated: boolean; device: Device | null; csrf: string; test_only?: boolean }
let csrf = '';
let installed = false;
export function setSecurityToken(value: string) { csrf = value; }
export function installSecureFetch() {
  if (installed) return;
  installed = true;
  const original = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input), location.origin);
    const method = (init?.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
    let options = init;
    if (url.origin === location.origin && url.pathname.startsWith('/api/') && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
      const headers = new Headers(input instanceof Request ? input.headers : undefined);
      new Headers(init?.headers).forEach((value, key) => headers.set(key, value));
      if (csrf) headers.set('X-Jarvis-CSRF', csrf);
      options = { ...init, headers };
    }
    const response = await original(input, options);
    if ([401, 403].includes(response.status) && url.pathname.startsWith('/api/')) {
      const data = await response.clone().json().catch(() => null);
      if (data?.error?.code === 'access_denied') window.dispatchEvent(new Event('jarvis-access-lost'));
    }
    return response;
  };
}

export async function accessRequest<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch('/api/auth' + path, { method, cache: 'no-store', signal: AbortSignal.timeout(6000),
    headers: { 'Content-Type': 'application/json' }, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
  const value = await response.json().catch(() => null);
  if (!response.ok) throw new Error(value?.error?.message || `Access request failed (HTTP ${response.status}).`);
  return value as T;
}
