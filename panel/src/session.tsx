// Who is signed in. Loaded once on start; refreshed after sign-in steps.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, SESSION_PATH, setCsrf } from "./api";
import type { SessionState, User } from "./types";

interface SessionValue {
  state: SessionState | null;
  loading: boolean;
  user: User | null;
  accept: (state: SessionState) => void;
  reload: () => Promise<void>;
  signOut: () => Promise<void>;
}

const SessionContext = createContext<SessionValue>(null as unknown as SessionValue);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState | null>(null);
  const [loading, setLoading] = useState(true);
  const signedIn = useRef(false);
  signedIn.current = state !== null;

  const accept = useCallback((next: SessionState) => {
    setCsrf(next.csrf_token);
    setState(next);
  }, []);

  const reload = useCallback(async () => {
    try {
      accept(await api.get<SessionState>(SESSION_PATH));
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) throw error;
      setCsrf("");
      setState(null);
    } finally {
      setLoading(false);
    }
  }, [accept]);

  const signOut = useCallback(async () => {
    try {
      await api.post("/api/v1/auth/logout");
    } finally {
      setCsrf("");
      setState(null);
    }
  }, []);

  useEffect(() => {
    void reload();
    // A request that finds the session gone (expired, revoked elsewhere) sends us back to sign-in.
    // Only a signed-in panel needs to find out; on the sign-in screen nothing changes.
    const lost = () => {
      if (signedIn.current) void reload();
    };
    window.addEventListener("session-lost", lost);
    return () => window.removeEventListener("session-lost", lost);
  }, [reload]);

  return (
    <SessionContext.Provider value={{ state, loading, user: state?.user ?? null, accept, reload, signOut }}>
      {children}
    </SessionContext.Provider>
  );
}

export const useSession = () => useContext(SessionContext);

/** The signed-in user; only used inside the authenticated part of the panel. */
export function useUser(): User {
  const { user } = useSession();
  if (!user) throw new Error("not signed in");
  return user;
}
