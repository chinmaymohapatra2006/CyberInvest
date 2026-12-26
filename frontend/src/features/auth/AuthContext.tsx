import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState
} from "react";

import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type { AuthenticatedUser, SessionStatusResponse } from "../../types/api";

export interface AuthContextValue {
  loading: boolean;
  authenticated: boolean;
  isLocked: boolean;
  user: AuthenticatedUser | null;
  bootstrapRequired: boolean;
  inactivityLockSeconds: number;
  login: (username: string, password: string) => Promise<void>;
  unlock: (password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshSession: () => Promise<void>;
  applySessionResponse: (resp: SessionStatusResponse) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export interface AuthProviderProps {
  client: CyberInvestApiClient;
  children: React.ReactNode;
}

export const AuthProvider: React.FC<AuthProviderProps> = ({ client, children }) => {
  const [loading, setLoading] = useState<boolean>(true);
  const [authenticated, setAuthenticated] = useState<boolean>(false);
  const [isLocked, setIsLocked] = useState<boolean>(false);
  const [user, setUser] = useState<AuthenticatedUser | null>(null);
  const [bootstrapRequired, setBootstrapRequired] = useState<boolean>(false);
  const [inactivityLockSeconds, setInactivityLockSeconds] = useState<number>(1800);

  const clearAuthState = useCallback(() => {
    setAuthenticated(false);
    setIsLocked(false);
    setUser(null);
    client.clearCsrfToken();
  }, [client]);

  const applySessionResponse = useCallback((resp: SessionStatusResponse) => {
    setAuthenticated(resp.authenticated);
    setIsLocked(resp.is_locked);
    setUser(resp.user);
    setInactivityLockSeconds(resp.inactivity_lock_seconds);
    setBootstrapRequired(false);
  }, []);

  const refreshSession = useCallback(async () => {
    try {
      const boot = await client.getBootstrapStatus();
      setBootstrapRequired(boot.bootstrap_required);
    } catch {
      // Ignore if backend is offline; health banner surfaces connectivity.
    }

    try {
      const sess = await client.getSession();
      applySessionResponse(sess);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 423) {
        setAuthenticated(true);
        setIsLocked(true);
      } else {
        clearAuthState();
      }
    } finally {
      setLoading(false);
    }
  }, [applySessionResponse, clearAuthState, client]);

  useEffect(() => {
    client.setSessionSignalHandler((statusCode) => {
      if (statusCode === 423) {
        setIsLocked(true);
      } else if (statusCode === 401) {
        clearAuthState();
      }
    });
    return () => {
      client.setSessionSignalHandler(null);
    };
  }, [clearAuthState, client]);

  useEffect(() => {
    void refreshSession();
  }, [refreshSession]);

  // UX-only client inactivity timer that triggers a non-extending backend /session check.
  // Backend remains the authoritative enforcement boundary.
  useEffect(() => {
    if (!authenticated || isLocked) {
      return;
    }
    const timer = globalThis.setInterval(() => {
      void client
        .getSession()
        .then((sess) => {
          if (sess.is_locked) {
            setIsLocked(true);
          }
        })
        .catch((err) => {
          if (err instanceof ApiClientError && err.status === 423) {
            setIsLocked(true);
          } else if (err instanceof ApiClientError && err.status === 401) {
            clearAuthState();
          }
        });
    }, Math.min(Math.max(inactivityLockSeconds * 1000, 15000), 60000));
    return () => globalThis.clearInterval(timer);
  }, [authenticated, isLocked, inactivityLockSeconds, client, clearAuthState]);

  const login = useCallback(
    async (username: string, password: string) => {
      const resp = await client.login(username, password);
      applySessionResponse(resp);
    },
    [applySessionResponse, client]
  );

  const unlock = useCallback(
    async (password: string) => {
      const resp = await client.unlockSession(password);
      applySessionResponse(resp);
    },
    [applySessionResponse, client]
  );

  const logout = useCallback(async () => {
    try {
      await client.logout();
    } finally {
      clearAuthState();
    }
  }, [clearAuthState, client]);

  const value = useMemo<AuthContextValue>(
    () => ({
      loading,
      authenticated,
      isLocked,
      user,
      bootstrapRequired,
      inactivityLockSeconds,
      login,
      unlock,
      logout,
      refreshSession,
      applySessionResponse
    }),
    [
      loading,
      authenticated,
      isLocked,
      user,
      bootstrapRequired,
      inactivityLockSeconds,
      login,
      unlock,
      logout,
      refreshSession,
      applySessionResponse
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
