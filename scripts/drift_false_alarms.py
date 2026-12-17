"""How often does the drift detector raise a false alarm on pure random noise, and does it still catch a real shift?

   python -m scripts.drift_false_alarms

Weekly sentiment shares are simulated as pure sampling noise (a fixed share of posts is negative or positive each
week, and only the random choice of posts varies). Nothing is learned from data, so this measures the detector itself.
Both settings see exactly the same simulated weeks. A "false sustained alert" is two flagged weeks in a row with
no real change anywhere, which is what the dashboard would show as an alert.
"""
import numpy as np
import pandas as pd

from src.drift.zscore_drift import detect_drift_series, first_sustained_alert

SETTINGS = {
    "original (12-week baseline)": dict(window=12),
    "steadier (26 weeks, lone flags return)": dict(window=26, blip_return=True),
}
WEEKS, SIMS, DRIFT_AT, SHIFT = 60, 300, 40, 0.08          # a real shift: negative +8 points, positive -8 points


def flags(neg, pos, **kw):
    idx = pd.date_range("2024-01-01", periods=len(neg), freq="W-MON")
    a = detect_drift_series(pd.Series(neg, index=idx), **kw)["flag"].to_numpy()
    b = detect_drift_series(pd.Series(pos, index=idx), **kw)["flag"].to_numpy()
    return a | b


def run(n, seed=1):
    rng = np.random.default_rng(seed)
    out = {name: dict(fr=[], fs=[], det=[], delay=[]) for name in SETTINGS}
    for _ in range(SIMS):
        quiet = (rng.binomial(n, 0.14, WEEKS) / n * 100, rng.binomial(n, 0.74, WEEKS) / n * 100)
        pn, pp = np.full(WEEKS, 0.14), np.full(WEEKS, 0.74)
        pn[DRIFT_AT:] += SHIFT
        pp[DRIFT_AT:] -= SHIFT
        moved = (rng.binomial(n, pn) / n * 100, rng.binomial(n, pp) / n * 100)
        for name, kw in SETTINGS.items():
            f = flags(*quiet, **kw)
            out[name]["fr"].append(f[8:].mean())
            out[name]["fs"].append(first_sustained_alert(pd.Series(f)) is not None)
            g = flags(*moved, **kw)
            hit = np.where(g[DRIFT_AT:])[0]
            out[name]["det"].append(len(hit) > 0)
            out[name]["delay"].append(hit[0] if len(hit) else np.nan)
    return out


if __name__ == "__main__":
    print(f"{SIMS} simulated {WEEKS}-week series per row. Real shift: negative +{SHIFT*100:.0f} points from week {DRIFT_AT}.")
    for n in (120, 300):
        res = run(n)
        print(f"\n{n} posts a week")
        print(f"{'setting':42}{'false flags/week':>18}{'false sustained alert':>23}{'real shift caught':>19}{'weeks to catch':>16}")
        for name, r in res.items():
            print(f"{name:42}{np.mean(r['fr'])*100:>17.1f}%{np.mean(r['fs'])*100:>22.1f}%{np.mean(r['det'])*100:>18.1f}%{np.nanmean(r['delay']):>16.1f}")
