import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { BrandProvider, useBrand } from "../../context/BrandContext";
import { DatasetProvider, useDataset } from "../../context/DatasetContext";
import { SITE } from "../../config/site";
import { useFetch } from "../../lib/api";
import Logo from "../layout/Logo";
import RequireAuth from "./RequireAuth";

const NAV = [
  { to: "/dashboard", label: "Overview", end: true },
  { to: "/dashboard/trends", label: "Trends and drift" },
  { to: "/dashboard/bots", label: "Bot filtering" },
  { to: "/dashboard/explanations", label: "Explanations" },
  { to: "/dashboard/compare", label: "Compare brands" },
  { to: "/dashboard/models", label: "Models" },
];

function Sidebar() {
  const { user, logout } = useAuth();
  const { brands, brand, setBrand } = useBrand();
  const { botFilter, label } = useDataset();
  const navigate = useNavigate();
  const health = useFetch("/api/health");
  const live = Boolean(health.data);

  const signOut = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <aside className="flex flex-col gap-6 bg-ink-950 px-5 py-6 text-paper md:sticky md:top-0 md:h-screen">
      <Link to="/" className="flex items-center gap-3">
        <Logo className="h-10 w-10" />
        <span className="font-display text-xl">{SITE.name}</span>
      </Link>

      <div>
        <label htmlFor="brand" className="mb-2 block text-xs font-semibold uppercase tracking-[0.12em] text-paper/60">
          {brands.length > 1 ? "Brand" : "Your brand"}
        </label>
        {brands.length > 1 ? (
          <select
            id="brand"
            value={brand ?? ""}
            onChange={(e) => setBrand(e.target.value)}
            className="w-full rounded-md border border-paper/20 bg-ink-900 px-3 py-2 text-sm text-paper"
          >
            {brands.map((b) => (
              <option key={b} value={b}>
                {b}
              </option>
            ))}
          </select>
        ) : (
          <p id="brand" className="rounded-md border border-paper/20 bg-ink-900 px-3 py-2 text-sm text-paper">
            {brand ?? "Loading…"}
          </p>
        )}
      </div>

      <nav aria-label="Dashboard" className="-mx-1 flex gap-1 overflow-x-auto md:flex-col md:overflow-visible">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              `whitespace-nowrap rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                isActive ? "bg-ink-900 text-brass-dim" : "text-paper/75 hover:bg-ink-900 hover:text-paper"
              }`
            }
          >
            {item.to === "/dashboard/bots" && !botFilter ? "Bot filtering (off)" : item.label}
          </NavLink>
        ))}
      </nav>

      <div className="mt-auto space-y-3 border-t border-paper/10 pt-4 text-xs text-paper/70">
        <div>
          <p className="truncate text-sm text-paper">{user?.name || user?.email}</p>
          <p className="truncate">{user?.name ? user.email : ""}</p>
          <p>{user?.role === "platform_admin" ? "Platform admin" : "Brand admin"}</p>
        </div>
        <button type="button" onClick={signOut} className="w-full rounded-md border border-paper/25 px-3 py-2 text-sm text-paper hover:bg-ink-900">
          Sign out
        </button>
        <p className="flex items-center gap-2">
          <span className={`h-2 w-2 rounded-full ${live ? "bg-emerald-400" : "bg-brass-dim"}`} aria-hidden="true" />
          {live ? "API connected" : health.loading ? "Checking API…" : "API not reachable"}
        </p>
        <p>{label}</p>
        <Link to="/" className="inline-block text-paper/80 underline underline-offset-4 decoration-paper/30 hover:text-paper">
          Back to the website
        </Link>
      </div>
    </aside>
  );
}

export default function DashboardLayout() {
  return (
    <RequireAuth>
      <BrandProvider>
        <DatasetProvider>
        <div className="min-h-screen md:grid md:grid-cols-[240px_1fr]">
          <Sidebar />
          <main className="mx-auto w-full max-w-5xl px-6 py-10 md:px-10">
            <Outlet />
          </main>
        </div>
        </DatasetProvider>
      </BrandProvider>
    </RequireAuth>
  );
}
