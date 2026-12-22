import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api, setUnauthorizedHandler, tokens, unwrap, type Schemas } from "./client";

interface AuthState {
  me: Schemas["MeResponse"] | undefined;
  loading: boolean;
  loggedIn: boolean;
  login: (email: string, password: string) => Promise<void>;
  loginDemo: () => Promise<void>;
  logout: () => Promise<void>;
  firmId: string | null;
  firmName: string | null;
  isFirmStaff: boolean;
  ownCompanyId: string | null;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [loggedIn, setLoggedIn] = useState(Boolean(tokens.access));

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setLoggedIn(false);
      queryClient.clear();
    });
  }, [queryClient]);

  const meQuery = useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/api/v1/me")),
    enabled: loggedIn,
    staleTime: 5 * 60_000,
  });

  const login = useCallback(
    async (email: string, password: string) => {
      const body = await unwrap(api.POST("/api/v1/auth/login", { body: { email, password } }));
      tokens.set(body.access_token, body.refresh_token);
      queryClient.clear();
      setLoggedIn(true);
    },
    [queryClient],
  );

  const loginDemo = useCallback(async () => {
    const demo = await unwrap(api.GET("/api/v1/auth/demo"));
    if (!demo.enabled || !demo.email || !demo.password) throw new Error("A demo está desativada neste ambiente.");
    await login(demo.email, demo.password);
  }, [login]);

  const logout = useCallback(async () => {
    const refresh = tokens.refresh;
    if (refresh) {
      await api.POST("/api/v1/auth/logout", { body: { refresh_token: refresh } }).catch(() => undefined);
    }
    tokens.clear();
    queryClient.clear();
    setLoggedIn(false);
  }, [queryClient]);

  const value = useMemo<AuthState>(() => {
    const me = meQuery.data;
    const firm = me?.memberships.find((m) => m.role === "firm_admin" || m.role === "firm_analyst");
    const owner = me?.memberships.find((m) => m.role === "business_owner");
    return {
      me,
      loading: loggedIn && meQuery.isLoading,
      loggedIn,
      login,
      loginDemo,
      logout,
      firmId: firm?.firm_id ?? owner?.firm_id ?? null,
      firmName: firm?.firm_name ?? owner?.firm_name ?? null,
      isFirmStaff: Boolean(firm),
      ownCompanyId: firm ? null : (owner?.company_id ?? null),
    };
  }, [meQuery.data, meQuery.isLoading, loggedIn, login, loginDemo, logout]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth fora do AuthProvider");
  return ctx;
}
