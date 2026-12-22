"""Checks applied to AI-written summaries. The AI only rewrites a verified draft; these reject a rewrite
that invents a number, drops the key figures, or flips the direction of a change."""
import re


class Ungrounded(Exception):
    """The AI text quoted a number that is not in the data."""


class Vague(Exception):
    """The AI text left out the key figures of the verified draft."""


class Overstated(Exception):
    """The AI text added dramatic or minimising words that the verified draft does not use."""


class Locked(Exception):
    """The AI text described the effect of the bots, a sentence that only the rules may write."""


class Misdated(Exception):
    """The AI text put a number on the wrong period (for example an average described as 'the previous week')."""


class Reversed(Exception):
    """The AI text flipped the direction of a change (rose vs fell, higher vs lower)."""


# which facts each dashboard page may use, so a Models summary cannot borrow numbers from Nova's drift
_FOCUS_KEYS = {
    "overview": None,
    "drift": ("brand", "data_is_synthetic", "method", "period", "drift", "sentiment_after_filtering"),
    "bots": ("brand", "data_is_synthetic", "period", "bots"),
    "models": ("brand", "data_is_synthetic", "models", "models_identical"),
}


def focus_facts(facts, focus):
    keys = _FOCUS_KEYS.get(focus)
    return facts if keys is None else {k: facts[k] for k in keys if k in facts}


# ---- 1. numbers must exist in the facts ----
def _numbers(text):
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))]


def _allowed_numbers(facts):
    vals = []

    def walk(o):
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            v = abs(float(o))                            # text often says "3.3 above" for a stored -3.3
            vals.append(v)
            if 0 < v <= 1:
                vals.append(v * 100)                     # a stored 0.9166 is written as 91.7%
        elif isinstance(o, str):
            vals.extend(_numbers(o))
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(facts)
    d = facts.get("drift", {})
    w = facts.get("bots", {}).get("window", {})
    pairs = []
    if d:
        pairs += [(d["recent"]["negative"], d["baseline"]["negative"]),
                  (d["recent"]["positive"], d["baseline"]["positive"])]
    if w:
        pairs += [(w["negative_after_filtering"], w["negative_before_filtering"]),
                  (w["positive_after_filtering"], w["positive_before_filtering"])]
    for a, b in pairs:
        if a is not None and b is not None:
            vals.append(abs(a - b))                      # a change between two stored numbers is allowed
    return vals


def check_grounded(result, facts):
    """Raise Ungrounded if the text quotes a percentage, decimal or large number that is not in the facts."""
    allowed = _allowed_numbers(facts)
    text = " ".join([result["headline"], result["summary"], *result["key_points"],
                     *result["watch_outs"], *result["next_steps"]]).replace(",", "")
    bad = []
    for m in re.finditer(r"(\d+(?:\.\d+)?)(\s*%)?", text):
        n = float(m.group(1))
        if not ("." in m.group(1) or m.group(2) or n >= 13):
            continue                                     # small whole numbers ("two weeks", "step 3") are not checked
        if not any(abs(n - v) <= 0.051 or abs(n - round(v)) < 1e-9 for v in allowed):
            bad.append(m.group(1))
    if bad:
        raise Ungrounded(", ".join(sorted(set(bad))[:4]))


# ---- 2. the key figures must survive ----
def check_covers(result, draft):
    """Raise Vague if the AI text drops the key figures (percentages, decimals) of the verified draft."""
    key = [float(m.group(1)) for m in re.finditer(r"(\d+(?:\.\d+)?)(\s*%)?", (draft["headline"] + " " + draft["summary"]).replace(",", ""))
           if "." in m.group(1) or m.group(2)]
    if not key:
        return
    text = " ".join([result["headline"], result["summary"], *result["key_points"]]).replace(",", "")
    said = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
    kept = sum(1 for n in key if any(abs(n - h) <= 0.051 or abs(round(n) - h) < 1e-9 for h in said))
    need = min(2, len(key))
    if kept < need:
        raise Vague(f"only {kept} of {len(key)} key figures kept")


# ---- 3. the direction of a change must survive ----
_UP = {"raised", "higher", "greater", "increase", "increased", "increases", "rise", "rose", "risen", "rising", "grew", "climbed", "above"}
_DOWN = {"lowered", "lower", "decrease", "decreased", "decreases", "fall", "fell", "fallen", "falling", "drop", "dropped",
         "declined", "decline", "reduced", "smaller", "dip", "dipped", "below"}


def _clauses(text):
    return [c.strip() for c in re.split(r"(?<=[.;!?])\s+|,\s+(?=(?:while|but|and|so|which)\b)", text) if c.strip()]


def _clauses_of(fields):
    for field in fields:
        yield from _clauses(field)


def _polarity(clause):
    words = set(re.findall(r"[a-z]+", clause.lower()))
    up, down = bool(words & _UP), bool(words & _DOWN)
    return 1 if up and not down else -1 if down and not up else 0


def _decimals(clause):
    return {round(float(x), 1) for x in re.findall(r"\d+\.\d+", clause.replace(",", ""))}


def check_direction(result, draft):
    """Raise Reversed if a clause reuses a figure from the draft but flips its direction.
    A figure the draft itself uses in both directions (an average that appears in two sentences) is ambiguous and skipped."""
    ref = {}
    for c in _clauses_of([draft["summary"], *draft["key_points"]]):
        p = _polarity(c)
        if p:
            for d in _decimals(c):
                ref.setdefault(d, set()).add(p)
    for c in _clauses_of([result["summary"], *result["key_points"]]):
        p, n = _polarity(c), _decimals(c)
        if not p or not n:
            continue
        for d in n:
            if d in ref and p not in ref[d]:
                raise Reversed(str(d))


# ---- 4. the AI may not add drama (or understatement) the draft does not have ----
_TONE = {"significant", "significantly", "sharp", "sharply", "dramatic", "dramatically", "slight", "slightly",
         "minor", "minimal", "massive", "huge", "plummeted", "soared", "surged", "skyrocketed", "crashed",
         "big", "major", "alarming", "worrying", "concerning", "serious", "great", "impressive",
         "due", "because", "means", "therefore", "thus", "indicating", "indicates", "suggesting",
         "suggests", "caused", "causing", "driven"}


def check_tone(result, draft):
    """Raise Overstated if the AI text uses an intensity word that the draft does not use."""
    def words(r):
        return set(re.findall(r"[a-z]+", " ".join([r["headline"], r["summary"], *r["key_points"],
                                                    *r["watch_outs"], *r["next_steps"]]).lower()))
    extra = sorted((words(result) & _TONE) - words(draft))
    if extra:
        raise Overstated(", ".join(extra))


# ---- 5. only the rules may describe what the bots do to the numbers ----
_EFFECT = {"raised", "lowered", "lower", "higher", "increase", "increased", "decrease", "decreased", "pulling",
           "pushing", "hid", "hide", "hides", "hiding", "inflated", "skewed", "masked", "distorted", "removal", "removing"}


def check_locked(result, draft):
    """Raise Locked if a sentence ties bots to a change in sentiment. The draft's locked sentence says it already."""
    if not draft.get("locked"):
        return
    for sentence in (x for f in [result["summary"], *result["key_points"]] for x in re.split(r"(?<=[.;!?])\s+", f)):
        w = set(re.findall(r"[a-z]+", sentence.lower()))
        if (w & {"bot", "bots"}) and (w & {"negative", "positive", "sentiment"}) and (w & _EFFECT):
            raise Locked(sentence.strip()[:60])


# ---- 6. numbers must sit on the right period ----
_THIS_WEEK = re.compile(r"\b(latest|current|this|last|previous|prior) (?:week|month)\b")


def check_period(result, facts):
    """Raise Misdated if a sentence about 'the latest week' uses other periods' figures, or names a week we hold no data for."""
    d = facts.get("drift")
    if not d:
        return
    lw, base = d["latest_week"], d["baseline"]
    ok = [lw["negative"], lw["positive"], base["negative"], base["positive"]]
    for c in _clauses_of([result["headline"], result["summary"], *result["key_points"]]):
        m = _THIS_WEEK.search(c.lower())
        if not m:
            continue
        if m.group(1) in ("last", "previous", "prior"):
            raise Misdated(m.group(0))                   # we only hold the latest week and period averages
        for n in _decimals(c):
            if not any(abs(n - v) <= 0.06 for v in ok):
                raise Misdated(f"{n} is not a latest-week figure")
