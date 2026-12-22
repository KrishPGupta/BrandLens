"""Turn the Yelp Open Dataset into the CSV the pipeline reads.

   export BRANDLENS_CONFIG=config/yelp.yaml
   python -m src.data.yelp_adapter --yelp-dir ~/yelp_dataset --list-brands
   python -m src.data.yelp_adapter --yelp-dir ~/yelp_dataset \\
       --brands "Chipotle Mexican Grill:Chipotle" Starbucks "McDonald's" \\
       --start 2015-01-01 --end 2019-12-31 --max-per-brand 40000

A brand is a restaurant chain: every Yelp business with that exact name. "Yelp name:Label" shows a shorter label.
The three big JSON-lines files are read as streams, so this fits in 8 GB of memory. The Yelp files stay where they
are (their terms forbid redistribution); the output goes to data.csv_path in the active config, under the
git-ignored data/ folder. Reviewer ids are replaced by salted hashes.

Labels come from the star rating: 1-2 negative, 3 neutral, 4-5 positive. Reviewer context (fans, friends, reviews
written, account age at review time) is kept for completeness; the bot filter is off for this dataset.
"""
import argparse
import hashlib
import hmac
import io
import json
import re
import secrets
import sys
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from src.config import ROOT, load_config

BAD_LABEL = re.compile(r"[&#?/%+\\]")          # characters that would break a web address
COLUMNS = ["post_id", "brand", "text", "timestamp", "label", "user_id",
           "followers", "following", "account_age_days", "statuses_count"]


def _norm(name):
    return name.replace("\u2019", "'").strip().lower()


class TarMember:
    """One JSON file inside the Yelp .tar, read in place so the 9 GB never has to be unpacked."""

    def __init__(self, tar_path, name):
        self.tar_path, self.name = tar_path, name

    def __str__(self):
        return f"{self.tar_path}:{self.name}"


def _find(folder, kind):
    folder = Path(folder).expanduser()
    if folder.is_file():
        if not tarfile.is_tarfile(folder):
            sys.exit(f"{folder} is a file but not a .tar archive. Point --yelp-dir at the unpacked folder or at yelp_dataset.tar.")
        with tarfile.open(folder) as tar:
            names = [m.name for m in tar.getmembers() if m.isfile() and m.name.endswith(".json") and kind in Path(m.name).name]
        if not names:
            sys.exit(f"No *{kind}*.json file inside {folder}.")
        if len(names) > 1:
            sys.exit(f"More than one *{kind}*.json file inside {folder}: {names}")
        return TarMember(folder, names[0])
    hits = sorted(folder.glob(f"*{kind}*.json"))
    if not hits:
        sys.exit(f"No *{kind}*.json file in {folder}. Unpack the Yelp download there first.")
    if len(hits) > 1:
        sys.exit(f"More than one *{kind}*.json file in {folder}: {[h.name for h in hits]}")
    return hits[0]


def _stream(path):
    if isinstance(path, TarMember):
        with tarfile.open(path.tar_path) as tar:
            for line in io.TextIOWrapper(tar.extractfile(path.name), encoding="utf-8"):
                if line.strip():
                    yield line
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield line


def _field(line, key):
    """The string value of `key` in a compact Yelp JSON line, found without parsing the whole line (None if absent)."""
    marker = f'"{key}":"'
    i = line.find(marker)
    if i < 0:
        return None
    start = i + len(marker)
    return line[start: line.find('"', start)]


def list_brands(business_file, top=40):
    stats = defaultdict(lambda: [0, 0])
    for line in _stream(business_file):
        b = json.loads(line)
        s = stats[b["name"]]
        s[0] += 1
        s[1] += int(b.get("review_count") or 0)
    print(f"{'name':42} {'locations':>9} {'reviews':>9}")
    for name, (loc, rev) in sorted(stats.items(), key=lambda kv: -kv[1][1])[:top]:
        print(f"{name[:42]:42} {loc:>9} {rev:>9}")


def parse_brands(specs):
    wanted = {}
    for spec in specs:
        yelp, _, label = spec.partition(":")
        yelp, label = yelp.strip(), (label or yelp).strip()
        if not yelp or BAD_LABEL.search(label):
            raise ValueError(f"Brand label {label!r} contains a character that breaks web addresses (& # ? / % + \\). "
                             f"Give a simpler label, for example \"{yelp}:Short\".")
        wanted[_norm(yelp)] = (yelp, label)
    return wanted


def business_ids(business_file, wanted):
    ids, locations = {}, Counter()
    for line in _stream(business_file):
        b = json.loads(line)
        hit = wanted.get(_norm(b["name"]))
        if hit:
            ids[b["business_id"]] = hit[1]
            locations[hit[1]] += 1
    return ids, locations


def read_reviews(review_file, ids, start=None, end=None):
    rows, scanned = [], 0
    for line in _stream(review_file):
        scanned += 1
        if scanned % 1_000_000 == 0:
            print(f"  ...{scanned:,} reviews scanned, {len(rows):,} kept", flush=True)
        bid = _field(line, "business_id")
        if bid is not None and bid not in ids:
            continue                                 # cheap skip: most reviews are for other businesses
        rec = json.loads(line)
        if rec["business_id"] not in ids:
            continue
        day = rec["date"][:10]
        if (start and day < start) or (end and day > end):
            continue
        rows.append((ids[rec["business_id"]], rec["user_id"], float(rec["stars"]), rec["text"], rec["date"]))
    return pd.DataFrame(rows, columns=["brand", "raw_user", "stars", "text", "date"])


def read_users(user_file, wanted):
    out, remaining = {}, set(wanted)
    for line in _stream(user_file):
        uid = _field(line, "user_id")
        if uid is not None and uid not in wanted:
            continue
        rec = json.loads(line)
        if rec["user_id"] not in wanted:
            continue
        fr = rec.get("friends")
        friends = len(fr) if isinstance(fr, list) else (0 if not fr or fr == "None" else fr.count(",") + 1)
        out[rec["user_id"]] = (int(rec.get("review_count") or 0), rec.get("yelping_since"), int(rec.get("fans") or 0), friends)
        remaining.discard(rec["user_id"])
        if not remaining:
            break
    return out


def stars_to_label(s):
    return "negative" if s <= 2 else ("neutral" if s == 3 else "positive")


def build(yelp_dir, brands, start=None, end=None, max_per_brand=40000, seed=42, salt=None):
    folder = Path(yelp_dir).expanduser()
    wanted = parse_brands(brands)
    ids, loc = business_ids(_find(folder, "business"), wanted)
    missing = [yelp for yelp, label in wanted.values() if label not in set(ids.values())]
    if missing:
        sys.exit(f"No Yelp business is named {missing}. Run with --list-brands to see exact names.")
    print("Locations found:", dict(loc))
    reviews = read_reviews(_find(folder, "review"), ids, start, end)
    if reviews.empty:
        sys.exit("No reviews matched those brands and dates.")
    reviews = pd.concat([g.sample(n=min(len(g), max_per_brand), random_state=seed)
                         for _, g in reviews.groupby("brand")], ignore_index=True)
    users = read_users(_find(folder, "user"), set(reviews["raw_user"]))
    u = pd.DataFrame.from_dict(users, orient="index", columns=["statuses_count", "since", "followers", "following"])
    df = reviews.join(u, on="raw_user")
    ts = pd.to_datetime(df["date"])
    df["timestamp"] = ts
    df["account_age_days"] = (ts - pd.to_datetime(df["since"])).dt.days.clip(lower=1).fillna(1).astype(int)
    for c in ["statuses_count", "followers", "following"]:
        df[c] = df[c].fillna(0).astype(int)
    salt = salt or secrets.token_bytes(16)
    hashed = {x: hmac.new(salt, x.encode(), hashlib.sha256).hexdigest()[:12] for x in df["raw_user"].unique()}
    df["user_id"] = df["raw_user"].map(hashed)
    df["label"] = df["stars"].map(stars_to_label)
    df["text"] = df["text"].str.replace(r"\s+", " ", regex=True).str.strip().str.slice(0, 1200)
    df = df.sort_values("timestamp").reset_index(drop=True)
    df["post_id"] = range(len(df))
    return df[COLUMNS]


def volume(source, brands, start=None, end=None):
    """Read-only: how many reviews each chain has per year, and in its densest four-year stretch per month and per week."""
    wanted = parse_brands(brands)
    ids, _ = business_ids(_find(source, "business"), wanted)
    missing = [yelp for yelp, label in wanted.values() if label not in set(ids.values())]
    if missing:
        sys.exit(f"No Yelp business is named {missing}. Run with --list-brands to see exact names.")
    df = read_reviews(_find(source, "review"), ids, start, end)
    ts = pd.to_datetime(df["date"])
    print("\nReviews per year")
    print(df.assign(year=ts.dt.year).pivot_table(index="year", columns="brand", values="stars", aggfunc="size", fill_value=0).to_string())
    print(f"\n{'brand':26}{'densest 4 years':>24}{'reviews/month':>15}{'reviews/week':>14}")
    for brand, g in df.assign(month=ts.dt.to_period("M")).groupby("brand"):
        m = g.groupby("month").size()
        m = m.reindex(pd.period_range(m.index.min(), m.index.max(), freq="M"), fill_value=0)
        roll = m.rolling(48).sum()
        if roll.notna().any():
            end_m = roll.idxmax()
            win = m[end_m - 47: end_m]
            print(f"{brand[:25]:26}{str(win.index[0]) + ' to ' + str(win.index[-1]):>24}{int(win.median()):>15}{win.median() * 12 / 52:>14.0f}")
        else:
            print(f"{brand[:25]:26}{'under 4 years of data':>24}")
    print("\nStable shares need roughly 150 or more reviews per period: that is the weekly or the monthly figure, whichever clears it.")


def summarize(df, period="W"):
    wk = df.assign(week=df["timestamp"].dt.to_period(period).dt.start_time)
    print(f"\n{'brand':16}{'reviews':>9}  {'first':10}  {'last':10}  {'neg%':>5}{'neu%':>6}{'pos%':>6}  "
          f"{'n/period: min':>13}{'p10':>6}{'median':>8}  periods<100")
    for brand, g in wk.groupby("brand"):
        n = g.groupby("week").size()
        full = n.reindex(pd.date_range(n.index.min(), n.index.max(), freq="MS" if period == "M" else "W-MON"), fill_value=0)
        lab = g["label"].value_counts(normalize=True) * 100
        print(f"{brand:16}{len(g):>9}  {g['timestamp'].min():%Y-%m-%d}  {g['timestamp'].max():%Y-%m-%d}  "
              f"{lab.get('negative', 0):>5.1f}{lab.get('neutral', 0):>6.1f}{lab.get('positive', 0):>6.1f}  "
              f"{full.min():>13}{int(full.quantile(0.1)):>6}{int(full.median()):>8}  {(full < 100).sum()}/{len(full)}")
    thin = [b for b, g in wk.groupby("brand") if g.groupby("week").size().median() < 150]
    if thin:
        unit = "month" if period == "M" else "week"
        print(f"\nThin: {thin} have a median under 150 reviews a {unit}, so {unit}ly shares will be noisy. "
              "Use more chains, a longer date window, or raise --max-per-brand.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Convert the Yelp Open Dataset for BrandLens")
    ap.add_argument("--yelp-dir", required=True, help="folder holding the unpacked Yelp .json files, or the yelp_dataset.tar itself")
    ap.add_argument("--list-brands", action="store_true", help="show the biggest chains and exit")
    ap.add_argument("--volume", action="store_true", help="show reviews per year for --brands and exit (read-only)")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--brands", nargs="+", help='chains to use: "Yelp name" or "Yelp name:Label"')
    ap.add_argument("--start", help="first review date, YYYY-MM-DD")
    ap.add_argument("--end", help="last review date, YYYY-MM-DD")
    ap.add_argument("--max-per-brand", type=int, default=40000)
    ap.add_argument("--out", help="output CSV (default: data.csv_path of the active config)")
    a = ap.parse_args(argv)

    if a.list_brands:
        list_brands(_find(a.yelp_dir, "business"), a.top)
        return
    if not a.brands:
        ap.error("give --brands, or --list-brands to see the choices")
    if a.volume:
        volume(a.yelp_dir, a.brands, a.start, a.end)
        return
    cfg = load_config()
    if cfg["data"]["source"] != "csv" and not a.out:
        sys.exit("The active config uses the demo data. Run:  export BRANDLENS_CONFIG=config/yelp.yaml  and try again.")
    out = Path(a.out) if a.out else Path(cfg["data"]["csv_path"])
    out = out if out.is_absolute() else ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    mock_marker = out.parent / ".mock"
    if (Path(a.yelp_dir).expanduser() / "MOCK_YELP_DATA.txt").exists():
        mock_marker.write_text("mock\n")
        print("NOTE: these are generated MOCK files, not real Yelp reviews. The dashboard will say so.")
    elif mock_marker.exists():
        mock_marker.unlink()
    salt_file = out.parent / ".salt"
    if not salt_file.exists():
        salt_file.write_bytes(secrets.token_bytes(16))
    df = build(a.yelp_dir, a.brands, a.start, a.end, a.max_per_brand, cfg["data"]["random_seed"], salt_file.read_bytes())
    df.to_csv(out, index=False)
    summarize(df, "M" if cfg["drift"].get("period") == "month" else "W")
    labels = list(dict.fromkeys(df["brand"]))
    print(f"\nSaved {len(df):,} reviews to {out}")
    if labels != list(cfg["brands"]) and set(labels) != set(cfg["brands"]):
        print(f"Edit `brands:` in the active config to:  brands: {json.dumps(labels)}")


if __name__ == "__main__":
    main()
