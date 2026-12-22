import { useBrand } from "../../context/BrandContext";
import { useDataset } from "../../context/DatasetContext";
import { useFetch } from "../../lib/api";
import { cap, fmtPeriod, num, pct } from "../../lib/format";
import LineChart from "../../components/dashboard/LineChart";
import Panel from "../../components/dashboard/Panel";
import { ErrorNote, Loading, PageHeader, Stat } from "../../components/dashboard/States";

const ORD = { 1: "1st", 2: "2nd", 3: "3rd" };
const nth = (n) => ORD[n] ?? `${n}th`;
const OTHERS = ["#7a8699", "#8f7fb0", "#6f9a8d", "#b08f6f"];
const RANKS = [
  ["negative_share", "Share of negative posts", "1st is the lowest"],
  ["positive_share", "Share of positive posts", "1st is the highest"],
  ["bot_share", "Bot activity", "1st is the least"],
  ["weeks_flagged", "Weeks flagged for review", "1st is the fewest"],
];
const SPLIT = [
  { key: "negative", label: "Negative", color: "var(--color-neg)" },
  { key: "neutral", label: "Neutral", color: "var(--color-neu)" },
  { key: "positive", label: "Positive", color: "var(--color-pos)" },
];

export default function ComparePage() {
  const { brand } = useBrand();
  const { botFilter, ready, unit } = useDataset();
  const { data, error, loading } = useFetch(brand ? `/api/compare?brand=${brand}` : null);

  if (!brand || !ready) return <Loading />;

  const brands = data?.brands ?? [];
  const weeks = [...new Set(brands.flatMap((b) => b.weekly.map((w) => w.week)))].sort();
  const rows = weeks.map((week) => {
    const row = { week };
    brands.forEach((b) => {
      const w = b.weekly.find((x) => x.week === week);
      if (w) {
        row[b.key] = w.negative;
        if (b.is_own) row.flag = w.flag;
      }
    });
    return row;
  });
  const series = brands.map((b, i) => ({
    key: b.key,
    label: b.is_own ? `${b.label} (you)` : b.label,
    color: b.is_own ? "var(--color-ink-900)" : OTHERS[i % OTHERS.length],
  }));

  return (
    <>
      <PageHeader
        eyebrow="Compare brands"
        title={`${brand} against the platform`}
        description="Your brand next to the other brands on BrandLens. Other brands are shown on headline numbers only; their alerts, explained posts and summaries stay private."
      />

      {error && <ErrorNote message={error} />}
      {loading && <Loading>Loading the comparison…</Loading>}

      {data && (
        <div className="space-y-6">
          <div className={`grid gap-5 sm:grid-cols-2 ${botFilter ? "lg:grid-cols-4" : "lg:grid-cols-3"}`}>
            {RANKS.filter(([key]) => botFilter || key !== "bot_share").map(([key, label, hint]) => (
              <Stat key={key} value={`${nth(data.ranks[key].rank)} of ${data.ranks[key].of}`} label={key === "weeks_flagged" ? `${cap(unit)}s flagged for review` : label} hint={hint} />
            ))}
          </div>

          <Panel label="Headline numbers">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <caption className="sr-only">Headline numbers for each brand</caption>
                <thead className="text-xs uppercase tracking-wider text-slate">
                  <tr>
                    {["Brand", "Posts", "Positive", "Neutral", "Negative", "Bot share", `${cap(unit)}s flagged`, `Latest ${unit}`].filter((h) => botFilter || h !== "Bot share").map((h) => (
                      <th key={h} scope="col" className="py-2 pr-4 font-semibold">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {brands.map((b) => (
                    <tr key={b.key} className={`border-t border-paper-line ${b.is_own ? "bg-paper-dim/60 font-medium" : ""}`}>
                      <th scope="row" className="py-3 pr-4 text-left text-ink-950">
                        {b.label}
                        {b.is_own && <span className="ml-2 tag">you</span>}
                      </th>
                      <td className="py-3 pr-4 text-slate">{num(b.posts)}</td>
                      <td className="py-3 pr-4 text-slate">{pct(b.sentiment.positive)}</td>
                      <td className="py-3 pr-4 text-slate">{pct(b.sentiment.neutral)}</td>
                      <td className="py-3 pr-4 text-slate">{pct(b.sentiment.negative)}</td>
                      {botFilter && <td className="py-3 pr-4 text-slate">{pct(b.bot_pct)}</td>}
                      <td className="py-3 pr-4 text-slate">{b.weeks_flagged}</td>
                      <td className="py-3 pr-4">
                        <span className={b.latest.status === "normal" ? "tag" : "tag tag-review"}>{b.latest.status === "normal" ? "Normal" : "Needs review"}</span>{" "}
                        <span className="text-xs text-slate">{fmtPeriod(b.latest.week, unit, true)}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-3 text-xs text-slate">{botFilter ? "Percentages exclude posts from suspected bots. " : ""}{data.anonymized ? "Other brands are shown anonymously." : ""}</p>
          </Panel>

          <Panel label={`${cap(unit)}ly share of negative posts`}>
            <LineChart rows={rows} unit={unit} series={series} label={`${cap(unit)}ly share of negative posts: ${brands.map((b) => b.label).join(", ")}`} />
            <p className="mt-3 text-xs text-slate">Shaded {unit}s were flagged for review on your brand.</p>
          </Panel>

          <Panel label="Sentiment split">
            <ul className="space-y-4">
              {brands.map((b) => (
                <li key={b.key}>
                  <p className={`mb-1.5 text-sm ${b.is_own ? "font-semibold text-ink-950" : "text-slate"}`}>{b.is_own ? `${b.label} (you)` : b.label}</p>
                  <div className="flex h-4 overflow-hidden rounded-full bg-paper-line" role="img" aria-label={SPLIT.map((s) => `${s.label} ${b.sentiment[s.key]}%`).join(", ")}>
                    {SPLIT.map((s) => (
                      <div key={s.key} style={{ width: `${b.sentiment[s.key]}%`, background: s.color }} />
                    ))}
                  </div>
                </li>
              ))}
            </ul>
            <ul className="mt-4 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate">
              {SPLIT.map((s) => (
                <li key={s.key} className="flex items-center gap-2">
                  <span className="h-3 w-3 rounded-sm" style={{ background: s.color }} aria-hidden="true" />
                  {s.label}
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      )}
    </>
  );
}
