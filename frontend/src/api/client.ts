export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(`${status}: ${detail}`);
  }
}

let onUnauthorized: (() => void) | null = null;

/** Registers a global 401 handler (e.g. drop the session so the app falls back to the login screen). */
export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler;
}

/**
 * Fires the registered 401 handler directly. `apiFetch` calls this itself on a 401 response;
 * this export lets non-HTTP transports (the notifications WebSocket's revocation close code
 * 4401) route into the same "session is gone" handling without duplicating it.
 */
export function triggerUnauthorized() {
  onUnauthorized?.();
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      detail = (await resp.json()).detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    if (resp.status === 401 && !path.startsWith("/api/auth/") && path !== "/api/me") {
      onUnauthorized?.();
    }
    throw new ApiError(resp.status, detail);
  }
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}
