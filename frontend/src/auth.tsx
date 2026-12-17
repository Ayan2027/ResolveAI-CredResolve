import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, tokenStore, type User } from "./api";

interface AuthState {
  user: User | null; permissions: string[]; loading: boolean;
  login: (email: string, password: string) => Promise<void>; logout: () => void; can: (p: string) => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [permissions, setPermissions] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!tokenStore.get()) { setLoading(false); return; }
    api<{ user: User; permissions: string[] }>("/api/auth/me")
      .then((r) => { setUser(r.user); setPermissions(r.permissions); })
      .catch(() => tokenStore.set(null))
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const r = await api<{ token: string; user: User; permissions: string[] }>("/api/auth/login", { body: { email, password } });
    tokenStore.set(r.token);
    setUser(r.user);
    setPermissions(r.permissions);
  }, []);

  const logout = useCallback(() => { tokenStore.set(null); setUser(null); setPermissions([]); }, []);
  const can = useCallback((p: string) => permissions.includes(p), [permissions]);

  return <AuthContext.Provider value={{ user, permissions, loading, login, logout, can }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
