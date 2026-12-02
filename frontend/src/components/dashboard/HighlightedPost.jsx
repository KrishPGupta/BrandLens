const norm = (w) => w.toLowerCase().replace(/[^a-z0-9']/g, "");

/** Shows the post with each word shaded by how much it pushed the label (green supports, red works against). */
export default function HighlightedPost({ text, tokens }) {
  const score = {};
  tokens.forEach((t) => {
    if (!t.token.includes(" ")) score[t.token] = t.shap_value;
  });
  const max = Math.max(...Object.values(score).map(Math.abs), 0.001);

  return (
    <p className="font-display text-xl leading-loose text-ink-950">
      {text.split(/(\s+)/).map((part, i) => {
        const v = /^\s+$/.test(part) ? undefined : score[norm(part)];
        if (v === undefined) return <span key={i}>{part}</span>;
        const strength = Math.min(1, Math.abs(v) / max);
        if (strength < 0.08) return <span key={i}>{part}</span>;          // barely mattered: leave it plain
        const rgb = v >= 0 ? "63,127,110" : "180,71,63";
        return (
          <mark
            key={i}
            title={`${v >= 0 ? "supports" : "works against"} the label (${v.toFixed(2)})`}
            className="rounded px-1 text-ink-950"
            style={{ background: `rgba(${rgb}, ${0.18 + 0.5 * strength})` }}
          >
            {part}
          </mark>
        );
      })}
    </p>
  );
}
