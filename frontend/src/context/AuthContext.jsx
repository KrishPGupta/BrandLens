import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { API_URL } from "../config/site";

const AuthContext = createContext({ user: null, loading: true, login: async () => ({ ok: false }), logout: async () => {} });
export const useAuth = () => useContext(AuthContext);

async function call(path, options = {}) {
  const res = await fetch(`${API_URL}${path}`, { credentials: "include", headers: { "Content-Type": "application/json" }, ...options });
  let body = null;
  try {
    body = await res.json();
  } catch {
    /* some answers have no body */
  }
  return { ok: res.ok, status: res.status, body };
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    call("/api/auth/me")
      .then((r) => alive && setUser(r.ok ? r.body.user : null))
      .catch(() => alive && setUser(null))
      .finally(() => alive && setLoading(false));
    const onSignedOut = () => setUser(null);
    window.addEventListener("brandlens:signed-out", onSignedOut);
    return () => {
      alive = false;
      window.removeEventListener("brandlens:signed-out", onSignedOut);
    };
  }, []);

  const login = useCallback(async (email, password) => {
    try {
      const r = await call("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
      if (r.ok) {
        setUser(r.body.user);
        return { ok: true };
      }
      if (r.status === 429) return { ok: false, message: "Too many failed attempts. Try again in 15 minutes." };
      if (r.status === 401) return { ok: false, message: "Invalid email or password." };
      return { ok: false, message: "Could not sign in. Please try again." };
    } catch {
      return { ok: false, message: `Cannot reach the API at ${API_URL}.` };
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await call("/api/auth/logout", { method: "POST" });
    } catch {
      /* the cookie will expire on its own */
    }
    setUser(null);
  }, []);

  return <AuthContext.Provider value={{ user, loading, login, logout }}>{children}</AuthContext.Provider>;
}
