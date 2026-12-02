import { useState } from "react";
import { useFetch } from "../../lib/api";
import Panel from "./Panel";

const KEY = "brandlens.summaryOpen";
const readOpen = () => {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
};

function Block({ title, items }) {
  if (!items?.length) return null;
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold text-ink-950 font-body">{title}</h3>
      <ul className="space-y-2 text-sm leading-relaxed text-slate">
        {items.map((t) => (
          <li key={t} className="flex gap-2">
            <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-brass" aria-hidden="true" />
            <span>{t}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Plain-English briefing for the current page. Collapsed by default so the page opens on the data. */
export default function AiSummary({ brand, focus = "overview", title = "In plain English" }) {
  const [nonce, setNonce] = useState(0);
  const [copied, setCopied] = useState(false);
  const [open, setOpen] = useState(readOpen);
  const path = brand ? `/api/brands/${brand}/summary?focus=${focus}${nonce ? `&refresh=true&_=${nonce}` : ""}` : null;
  const { data, error, loading } = useFetch(path);

  const toggle = () =>
    setOpen((o) => {
      const next = !o;
      try {
        localStorage.setItem(KEY, next ? "1" : "0");
      } catch {
        /* private mode: the choice just will not persist */
      }
      return next;
    });

  const copy = async () => {
    const text = [data.headline, "", data.summary, "", ...data.key_points.map((t) => `- ${t}`), "", ...data.next_steps.map((t) => `Next: ${t}`)].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* clipboard blocked: nothing to do */
    }
  };

  const lead = data ? data.summary.split(/(?<=[.!?])\s+/)[0] : "";

  return (
    <Panel label={title} className="mb-6" aria-busy={loading}>
      {loading && (
        <div role="status" aria-live="polite">
          <p className="text-sm text-slate">Writing the summary…</p>
          <div className="mt-3 space-y-2 animate-pulse" aria-hidden="true">
            <div className="h-5 w-2/3 rounded bg-paper-line/70" />
            <div className="h-4 w-5/6 rounded bg-paper-line/50" />
          </div>
        </div>
      )}

      {error && <p className="text-sm text-ink-950">{error}</p>}

      {data && (
        <>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            {data.source === "llm" ? (
              <span className="tag tag-ok">Written by AI{data.model ? ` · ${data.model}` : ""}</span>
            ) : (
              <span className="tag">Rule-based summary</span>
            )}
            <div className="flex gap-2">
              <button type="button" className="btn btn-ghost" onClick={copy}>
                {copied ? "Copied" : "Copy"}
              </button>
              <button type="button" className="btn btn-ghost" onClick={() => setNonce((n) => n + 1)}>
                Regenerate
              </button>
            </div>
          </div>

          <h3 className="font-display text-xl leading-snug text-ink-950 md:text-2xl">{data.headline}</h3>

          {!open && <p className="mt-2 max-w-3xl leading-relaxed text-ink-700">{lead}</p>}

          {open && (
            <>
              <p className="mt-3 max-w-3xl leading-relaxed text-ink-700">{data.summary}</p>
              <div className="mt-6 grid gap-6 md:grid-cols-3">
                <Block title="Key points" items={data.key_points} />
                <Block title="Watch out for" items={data.watch_outs} />
                <Block title="What to check next" items={data.next_steps} />
              </div>
              {data.note && <p className="mt-5 text-xs text-slate">{data.note}</p>}
              <details className="mt-4 text-sm">
                <summary className="cursor-pointer text-ink-700 underline underline-offset-4 decoration-ink-900/30">
                  Show the data this summary used
                </summary>
                <pre className="mt-3 max-h-72 overflow-auto rounded bg-paper-dim/70 p-4 text-xs leading-relaxed text-ink-950">{JSON.stringify(data.facts, null, 2)}</pre>
              </details>
            </>
          )}

          <button
            type="button"
            onClick={toggle}
            aria-expanded={open}
            className="mt-3 text-sm font-medium text-brass-deep underline underline-offset-4"
          >
            {open ? "Show less" : "Read more"}
          </button>
        </>
      )}
    </Panel>
  );
}
