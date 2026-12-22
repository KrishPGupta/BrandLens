import numpy as np
import pandas as pd
from src.config import load_config, resolve
from src.drift.aggregate import score_posts, weekly_distribution


def detect_drift_series(series, window=12, threshold=3.0, min_baseline_weeks=8, std_floor=1.0, blip_return=False):
    """Z-score each week against a rolling baseline of the previous `window` NON-FLAGGED weeks.
    With blip_return, a flagged week that is followed by a normal week goes back into the baseline: it was one noisy
    week, and leaving it out would shrink the baseline spread and cause more false flags. Two or more flagged weeks
    in a row stay out, which keeps a real shift from becoming the new normal."""
    vals = series.to_numpy(float)
    z = np.full(len(vals), np.nan)
    flag = np.zeros(len(vals), dtype=bool)
    clean = []                                   # indices of weeks not flagged
    pending, run = None, 0                       # a lone flagged week waiting to see what comes next
    for t, x in enumerate(vals):
        if np.isnan(x):
            continue
        base = vals[clean[-window:]]
        if len(base) >= min_baseline_weeks:
            sd = max(base.std(ddof=1), std_floor)
            z[t] = (x - base.mean()) / sd
            flag[t] = abs(z[t]) >= threshold
        if not blip_return:
            if not flag[t]:
                clean.append(t)
        elif flag[t]:
            run += 1
            pending = t if run == 1 else None
        else:
            if pending is not None:
                clean.append(pending)
            pending, run = None, 0
            clean.append(t)
    return pd.DataFrame({"z": z, "flag": flag}, index=series.index)


def detect_drift(weekly, window=12, threshold=3.0, min_baseline_weeks=8,
                 monitor=("negative", "positive"), blip_return=False):
    """weekly: output of weekly_distribution. Adds z_<label>, flag, driver, status columns."""
    out = weekly.copy()
    flags = pd.DataFrame(index=weekly.index)
    for lab in monitor:
        r = detect_drift_series(weekly[lab], window, threshold, min_baseline_weeks, blip_return=blip_return)
        out[f"z_{lab}"] = r["z"]
        flags[lab] = r["flag"]
    out["flag"] = flags.any(axis=1)
    drivers = []
    for i in range(len(out)):
        parts = [f"{lab} {'up' if out[f'z_{lab}'].iloc[i] > 0 else 'down'}"
                 for lab in monitor if flags[lab].iloc[i]]
        drivers.append(", ".join(parts))
    out["driver"] = drivers
    out["status"] = np.where(out["flag"], "needs review", "normal")   # flags, not verdicts
    return out


def first_sustained_alert(flag, min_run=2):
    """First week that starts a run of >= min_run consecutive flagged weeks."""
    f = flag.to_numpy(bool)
    for i in range(len(f) - min_run + 1):
        if f[i:i + min_run].all():
            return flag.index[i]
    return None


def run(cfg=None):
    cfg = cfg or load_config()
    d = cfg["drift"]
    params = dict(window=d["window"], threshold=d["z_threshold"], min_baseline_weeks=d["min_baseline_weeks"],
                  blip_return=bool(d.get("blip_return", False)))

    scored = score_posts(cfg)
    kept = scored[~scored["is_bot_pred"]]

    frames = []
    for brand in cfg["brands"]:
        res = detect_drift(weekly_distribution(kept, brand, cfg=cfg), **params)
        res.insert(0, "brand", brand)
        frames.append(res.reset_index())
        wk = [str(w.date()) for w in res.index[res["flag"]]]
        print(f"{brand}: {len(wk)} {d.get('period', 'week')}s flagged of {len(res)} {wk}")
    allres = pd.concat(frames, ignore_index=True)
    allres.to_csv(resolve(cfg, "processed") / "weekly_drift.csv", index=False)
    allres[allres["flag"]].to_csv(resolve(cfg, "reports") / "drift_alerts.csv", index=False)

    # show one brand in detail: the first with a sustained alert, else the first brand
    series = {b: allres[allres["brand"] == b].set_index("week") for b in cfg["brands"]}
    focus = next((b for b, s in series.items() if first_sustained_alert(s["flag"]) is not None), cfg["brands"][0])
    shown = series[focus]
    print(f"\n{focus} weekly (after bot filtering):")
    print(shown[["negative", "positive", "z_negative", "z_positive", "status", "driver"]].round(1).to_string())

    first = first_sustained_alert(shown["flag"])
    if first is None:
        print(f"\nNo sustained {focus} alert found.")
    else:
        print(f"\nFirst sustained {focus} alert: {first.date()}")
        for name, frame in [("after filtering ", kept), ("before filtering", scored)]:
            w = weekly_distribution(frame, focus, cfg=cfg)
            pre, post = w.loc[w.index < first, "negative"].mean(), w.loc[w.index >= first, "negative"].mean()
            print(f"  {name}: negative % {pre:.1f} -> {post:.1f}  (shift {post - pre:+.1f} pts)")
    return allres


if __name__ == "__main__":
    run()
