import { useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { SITE } from "../config/site";
import Logo from "../components/layout/Logo";

// after signing in, only ever go to a page inside the dashboard, never to another site
const safeNext = (raw) => (raw && raw.startsWith("/dashboard") ? raw : "/dashboard");

export default function LoginPage() {
  const { user, loading, login } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (!loading && user) return <Navigate to={next} replace />;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    const result = await login(email.trim(), password);
    setBusy(false);
    if (result.ok) navigate(next, { replace: true });
    else setError(result.message);
  };

  const field = "mt-1 w-full rounded-md border border-paper-line bg-white px-3 py-2.5 text-ink-950";

  return (
    <main className="grid min-h-screen place-items-center bg-paper px-6 py-12">
      <div className="w-full max-w-md">
        <Link to="/" className="mb-8 flex items-center justify-center gap-3 text-ink-950">
          <Logo className="h-11 w-11" />
          <span className="font-display text-2xl">{SITE.name}</span>
        </Link>

        <form onSubmit={submit} className="panel" aria-labelledby="signin-title">
          <h1 id="signin-title" className="font-display text-2xl text-ink-950">
            Sign in
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-slate">
            Brand admins see their own brand and how it compares with the others. Accounts are created by the platform admin.
          </p>

          <label htmlFor="email" className="mt-6 block text-sm font-medium text-ink-950">
            Email
          </label>
          <input id="email" name="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} className={field} />

          <label htmlFor="password" className="mt-4 block text-sm font-medium text-ink-950">
            Password
          </label>
          <input id="password" name="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className={field} />

          {error && (
            <p role="alert" className="mt-4 text-sm text-neg">
              {error}
            </p>
          )}

          <button type="submit" disabled={busy} className="btn mt-6 w-full justify-center">
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <p className="mt-6 text-center text-sm">
          <Link to="/" className="text-ink-700 underline underline-offset-4 decoration-ink-900/30 hover:text-ink-950">
            Back to the website
          </Link>
        </p>
      </div>
    </main>
  );
}
