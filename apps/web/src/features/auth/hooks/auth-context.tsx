"use client";

import * as React from "react";

import type { AuthResponse, UserPublic } from "../types/auth-types";
import { login as apiLogin, logout as apiLogout, me as apiMe, register as apiRegister } from "../api/auth-api";
import { clearTokens, getRefreshToken, setTokens } from "../utils/token-storage";

type AuthState =
  | { status: "loading"; user: null }
  | { status: "authenticated"; user: UserPublic }
  | { status: "unauthenticated"; user: null };

type AuthContextValue = {
  state: AuthState;
  register: (values: { email: string; password: string }) => Promise<void>;
  login: (values: { email: string; password: string }) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
};

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }): React.JSX.Element {
  const [state, setState] = React.useState<AuthState>({ status: "loading", user: null });

  const hydrate = React.useCallback(async () => {
    try {
      const user = await apiMe();
      setState({ status: "authenticated", user });
    } catch {
      clearTokens();
      setState({ status: "unauthenticated", user: null });
    }
  }, []);

  React.useEffect(() => {
    void hydrate();
  }, [hydrate]);

  const applyAuth = React.useCallback(async (resp: AuthResponse) => {
    setTokens(resp.tokens);
    setState({ status: "authenticated", user: resp.user });
  }, []);

  const register = React.useCallback(
    async (values: { email: string; password: string }) => {
      const resp = await apiRegister(values);
      await applyAuth(resp);
    },
    [applyAuth],
  );

  const login = React.useCallback(
    async (values: { email: string; password: string }) => {
      const resp = await apiLogin(values);
      await applyAuth(resp);
    },
    [applyAuth],
  );

  const logout = React.useCallback(async () => {
    const refreshToken = getRefreshToken();
    clearTokens();
    setState({ status: "unauthenticated", user: null });
    if (refreshToken) {
      await apiLogout({ refreshToken }).catch(() => undefined);
    }
  }, []);

  const refreshUser = React.useCallback(async () => {
    try {
      const user = await apiMe();
      setState({ status: "authenticated", user });
    } catch {
      // leave current state untouched on failure
    }
  }, []);

  return (
    <AuthContext.Provider value={{ state, register, login, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

