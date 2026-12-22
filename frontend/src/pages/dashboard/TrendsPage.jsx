import { useBrand } from "../../context/BrandContext";
import { useDataset } from "../../context/DatasetContext";
import { useFetch } from "../../lib/api";
import { cap, fmtPeriod, pct, signed } from "../../lib/format";
import AiSummary from "../../components/dashboard/AiSummary";
import LineChart from "../../components/dashboard/LineChart";
import Panel from "../../components/dashboard/Panel";
import { ErrorNote, Loading, PageHeader } from "../../components/dashboard/States";

const SENTIMENT = [
  { key: "negative", label: "Negative", color: "var(--color-neg)" },
  { key: "neutral", label: "Neutral", color: "var(--color-neu)" },
  { key: "positive", label: "Positive", color: "var(--color-pos)" },
];

export default function TrendsPage() {
  const { brand } = useBrand();
  const { botFilter, unit } = useDataset();
  const trend = useFetch(brand ? `/api/brands/${brand}/trend` : null);
  const alerts = useFetch(brand ? `/api/alerts?brand=${brand}` : null);

  if (!brand) return <Loading />;
  const err = trend.error || alerts.error;
  const weeks = trend.data?.weeks ?? [];
  const zMax = Math.max(4, Math.ceil(Math.max(0, ...weeks.flatMap((w) => [Math.abs(w.z_negative ?? 0), Math.abs(w.z_positive ?? 0)]))) + 1);
  const first = alerts.data?.first_sustained_alert;

  return (
    <>
      <PageHeader
        eyebrow="Trends and drift"
        title={`${brand}: ${unit} by ${unit}`}
        description={`Each ${unit} is compared with the ${unit}s before it. When sentiment moves further than normal ${unit}-to-${unit} variation, the ${unit} is flagged for a human to look at.`}
      />

      <AiSummary brand={brand} focus="drift" />

      {err && <ErrorNote message={err} />}
      {trend.loading && <Loading>Loading the trend…</Loading>}

      {trend.data && (
        <div className="space-y-6">
          <Panel label="Share of posts by sentiment">
            <LineChart rows={weeks} unit={unit} series={SENTIMENT} label={`${cap(unit)}ly sentiment shares for ${brand}`} />
            <p className="mt-3 text-xs text-slate">{botFilter ? "Bot-flagged posts are excluded. " : ""}Shaded {unit}s were flagged for review.</p>
          </Panel>

          <Panel label={`How far each ${unit} is from normal`}>
            <LineChart
              rows={weeks}
              unit={unit}
              series={[
                { key: "z_negative", label: "Negative (standard deviations)", color: "var(--color-neg)" },
                { key: "z_positive", label: "Positive (standard deviations)", color: "var(--color-pos)" },
              ]}
              yMin={-zMax}
              yMax={zMax}
              suffix=""
              hlines={[{ y: trend.data.z_threshold }, { y: -trend.data.z_threshold }]}
              label={`Distance from baseline for ${brand}`}
            />
            <p className="mt-3 text-xs text-slate">
              Each {unit} is measured against the previous {trend.data.window_weeks} normal {unit}s. The dashed lines at ±{trend.data.z_threshold} are the flagging threshold. The first {unit}s have no score because there is not yet enough history to compare against.
              {first ? ` The first sustained alert (two flagged ${unit}s in a row) began the ${unit} of ${fmtPeriod(first, unit, true)}.` : ` No sustained alert (two flagged ${unit}s in a row) has occurred.`}
            </p>
          </Panel>

          <Panel label={`Flagged ${unit}s`}>
            {alerts.data?.alerts.length === 0 && <p className="text-sm text-slate">No {unit}s were flagged for this brand.</p>}
            {alerts.data?.alerts.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs uppercase tracking-wider text-slate">
                    <tr>
                      <th className="py-2 pr-4 font-semibold">{cap(unit)} of</th>
                      <th className="py-2 pr-4 font-semibold">What moved</th>
                      <th className="py-2 pr-4 font-semibold">Negative</th>
                      <th className="py-2 pr-4 font-semibold">Positive</th>
                    </tr>
                  </thead>
                  <tbody>
                    {alerts.data.alerts.map((a) => (
                      <tr key={a.week} className="border-t border-paper-line">
                        <td className="py-2 pr-4 text-ink-950">{fmtPeriod(a.week, unit, true)}</td>
                        <td className="py-2 pr-4 text-slate">{a.driver}</td>
                        <td className="py-2 pr-4 text-slate">
                          {pct(a.negative)} <span className="text-slate/70">({signed(a.z_negative)} SD)</span>
                        </td>
                        <td className="py-2 pr-4 text-slate">
                          {pct(a.positive)} <span className="text-slate/70">({signed(a.z_positive)} SD)</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>
      )}
    </>
  );
}
