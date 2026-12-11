"""Compare your brand with the other brands on the platform, on headline numbers only.
Other brands' alerts, explained posts, summaries and bot details are never included."""
from typing import Optional

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request

from api.auth import CFG, authorize, current_user
from src.drift.zscore_drift import first_sustained_alert
from src.storage import db

router = APIRouter(dependencies=[Depends(authorize)])
LABELS = CFG["sentiment"]["labels"]


def _metrics(brand):
    weekly = db.query("SELECT week, negative, positive, flag FROM weekly_drift WHERE brand = ? ORDER BY week", (brand,), CFG)
    split = db.query("SELECT pred_label, COUNT(*) AS n FROM predictions WHERE brand = ? AND is_bot_pred = 0 GROUP BY pred_label", (brand,), CFG)
    tot = db.query("SELECT COUNT(*) AS total, SUM(is_bot_pred) AS bots FROM predictions WHERE brand = ?", (brand,), CFG).iloc[0]
    kept = int(split["n"].sum()) or 1
    weekly["flag"] = weekly["flag"].astype(bool)
    last = weekly.iloc[-1]
    return {
        "posts": int(split["n"].sum()),
        "bot_pct": round(100 * int(tot["bots"] or 0) / max(int(tot["total"]), 1), 1),
        "sentiment": {l: round(100 * int(split.loc[split["pred_label"] == l, "n"].sum()) / kept, 1) for l in LABELS},
        "weeks_flagged": int(weekly["flag"].sum()),
        "first_sustained_alert": first_sustained_alert(pd.Series(weekly["flag"].values, index=weekly["week"])),
        "latest": {"week": last["week"], "negative": round(float(last["negative"]), 1), "positive": round(float(last["positive"]), 1),
                   "status": "needs review" if last["flag"] else "normal"},
        "weekly": [{"week": r.week, "negative": round(float(r.negative), 1), "positive": round(float(r.positive), 1), "flag": bool(r.flag)}
                   for r in weekly.itertuples()],
    }


def _rank(own, values, better):
    """1 = best. Ties share a rank."""
    return 1 + sum(1 for v in values if (v < own if better == "low" else v > own))


@router.get("/api/compare", tags=["compare"])
def compare(request: Request, brand: Optional[str] = None, user: dict = Depends(current_user)):
    known = {b.lower(): b for b in CFG["brands"]}
    if brand is None:
        brand = (user["brands"] or CFG["brands"])[0]
    own = known.get(brand.lower())
    if own is None:
        raise HTTPException(404, "Unknown brand.")
    anonymize = bool(CFG.get("compare", {}).get("anonymize_others", False))
    data = {b: _metrics(b) for b in CFG["brands"]}
    others = sorted(b for b in CFG["brands"] if b != own)
    labels = {own: own, **{b: (f"Brand {chr(65 + i)}" if anonymize else b) for i, b in enumerate(others)}}

    rows = []
    for b in [own, *others]:
        m = data[b]
        row = {"key": labels[b], "label": labels[b], "is_own": b == own, "posts": m["posts"], "bot_pct": m["bot_pct"],
               "sentiment": m["sentiment"], "weeks_flagged": m["weeks_flagged"], "latest": m["latest"]}
        if b == own:
            row["first_sustained_alert"] = m["first_sustained_alert"]
            row["weekly"] = m["weekly"]
        else:                                        # other brands: trend lines only, no flags, no alert dates
            row["weekly"] = [{"week": w["week"], "negative": w["negative"], "positive": w["positive"]} for w in m["weekly"]]
        rows.append(row)

    mine = data[own]
    ranks = {
        "negative_share": {"rank": _rank(mine["sentiment"]["negative"], [d["sentiment"]["negative"] for d in data.values()], "low")},
        "positive_share": {"rank": _rank(mine["sentiment"]["positive"], [d["sentiment"]["positive"] for d in data.values()], "high")},
        "bot_share": {"rank": _rank(mine["bot_pct"], [d["bot_pct"] for d in data.values()], "low")},
        "weeks_flagged": {"rank": _rank(mine["weeks_flagged"], [d["weeks_flagged"] for d in data.values()], "low")},
    }
    for r in ranks.values():
        r["of"] = len(data)
    return {"brand": own, "anonymized": anonymize, "ranks": ranks, "brands": rows,
            "note": "Other brands are shown on headline numbers only."}
