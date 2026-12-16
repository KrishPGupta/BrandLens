"""Writes small files shaped exactly like the Yelp Open Dataset (compact JSON lines, same keys and key order),
so the adapter and the pipeline can be tried without the real download:
   python -m tests.yelp_mock /tmp/mock_yelp"""
import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

POS = ["delicious", "friendly", "great", "fresh", "amazing", "perfect", "love", "excellent"]
NEG = ["terrible", "cold", "rude", "slow", "disgusting", "awful", "worst", "dirty"]
NEU = ["okay", "average", "fine", "decent", "normal", "ordinary"]
FILLER = ["the staff", "my order", "the line", "this location", "lunch", "the drive through", "the coffee", "the burrito"]


def _id(prefix, n):
    return (prefix + str(n)).ljust(22, "x")[:22]


def make_yelp_files(folder, seed=0, weeks=60, per_week=120, drift_brand="Starbucks", drift_week=40,
                    brands=("Chipotle Mexican Grill", "Starbucks", "McDonald's"), start="2016-01-04"):
    rng = random.Random(seed)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    dump = lambda o: json.dumps(o, separators=(",", ":"))

    business, ids = [], {}
    for bi, name in enumerate(brands):
        ids[name] = [_id(f"B{bi}L", i) for i in range(4)]
        for bid in ids[name]:
            business.append({"business_id": bid, "name": name, "city": "Testville", "state": "AZ", "stars": 3.5,
                             "review_count": 500, "is_open": 1, "categories": "Restaurants"})
    others = [{"business_id": _id("OTH", i), "name": f"Local Place {i}", "city": "Testville", "state": "AZ", "stars": 4.0,
               "review_count": 20, "is_open": 1, "categories": "Food"} for i in range(6)]
    (folder / "yelp_academic_dataset_business.json").write_text("\n".join(dump(b) for b in business + others) + "\n")

    users = []
    for i in range(500):
        since = datetime(2008, 1, 1) + timedelta(days=rng.randrange(3000))
        users.append({"user_id": _id("U", i), "name": f"Person{i}", "review_count": rng.randrange(1, 400),
                      "yelping_since": since.strftime("%Y-%m-%d %H:%M:%S"),
                      "friends": ", ".join(_id("F", j) for j in range(rng.randrange(0, 6))) or "None",
                      "useful": 3, "funny": 1, "cool": 2, "fans": rng.randrange(0, 40), "elite": "", "average_stars": 3.7})
    (folder / "yelp_academic_dataset_user.json").write_text("\n".join(dump(u) for u in users) + "\n")

    t0 = datetime.fromisoformat(start)
    lines, rid = [], 0
    for w in range(weeks):
        for name in brands + tuple(f"Local Place {i}" for i in range(3)):
            drifting = name == drift_brand and w >= drift_week
            p = [0.34, 0.18, 0.14, 0.2, 0.14] if drifting else [0.07, 0.07, 0.12, 0.34, 0.40]      # stars 1..5
            n = per_week if name in brands else 10
            for _ in range(n):
                stars = rng.choices([1, 2, 3, 4, 5], weights=p)[0]
                words = rng.sample(NEG if stars <= 2 else (NEU if stars == 3 else POS), 2)
                text = f"{rng.choice(FILLER)} was {words[0]} and {words[1]}.\nWould {'not ' if stars <= 2 else ''}come back to {name}."
                bid = rng.choice(ids[name]) if name in ids else _id("OTH", rng.randrange(6))
                when = t0 + timedelta(weeks=w, seconds=rng.randrange(7 * 86400))
                lines.append(dump({"review_id": _id("R", rid), "user_id": _id("U", rng.randrange(500)), "business_id": bid,
                                   "stars": float(stars), "useful": 0, "funny": 0, "cool": 0, "text": text,
                                   "date": when.strftime("%Y-%m-%d %H:%M:%S")}))
                rid += 1
    rng.shuffle(lines)
    (folder / "yelp_academic_dataset_review.json").write_text("\n".join(lines) + "\n")
    (folder / "MOCK_YELP_DATA.txt").write_text("Generated test files. These are not real Yelp reviews.\n")
    return folder


if __name__ == "__main__":
    print("wrote", make_yelp_files(sys.argv[1] if len(sys.argv) > 1 else "mock_yelp"))
