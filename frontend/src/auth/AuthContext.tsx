import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiFetch, setUnauthorizedHandler } from "../api/client";

export interface UserInfo {
  username: string;
  display_name: string;
  role: string;
  region: string | null;
}

interface AuthState {
  user: UserInfo | null;
  loading: boolean;
  login: (username: string, password: string, totpCode: string) => Promise<void>;
  logout: () => Promise<void>;
  /** Public demo instance only: one-click sign-in as the read-only demo account. */
  demoLogin: () => Promise<void>;
}

export interface PublicDemoStatus {
  enabled: boolean;
}

function demoLoginRequest(): Promise<UserInfo> {
  return apiFetch<UserInfo>("/api/public-demo/login", { method: "POST" });
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [loading, setLoading] = useState(true);

  // No session yet: on a public demo instance (backend PUBLIC_DEMO=true) sign the visitor in
  // as the read-only demo account, so a shared link lands straight on the product. Anywhere
  // else `/api/public-demo` reports disabled (or 404s on an older backend) and the login page
  // shows as before.
  useEffect(() => {
    apiFetch<UserInfo>("/api/me")
      .catch(async () => {
        const demo = await apiFetch<PublicDemoStatus>("/api/public-demo").catch(() => null);
        return demo?.enabled ? demoLoginRequest() : null;
      })
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  // A 401 from any authenticated call means the session expired mid-use; drop back to login
  // rather than leaving the page stuck on a stale error state.
  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null));
    return () => setUnauthorizedHandler(null);
  }, []);

  const login = useCallback(async (username: string, password: string, totpCode: string) => {
    const info = await apiFetch<UserInfo>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password, totp_code: totpCode }),
    });
    setUser(info);
  }, []);

  const demoLogin = useCallback(async () => {
    setUser(await demoLoginRequest());
  }, []);

  const logout = useCallback(async () => {
    await apiFetch<void>("/api/auth/logout", { method: "POST" });
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, demoLogin }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
