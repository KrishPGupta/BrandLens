import copy

import pandas as pd

from src.config import ROOT, load_config
from src.data import yelp_adapter as ya
from src.drift.aggregate import add_week, period_code, weekly_distribution
from src.insights.summarize import _p, template_summary
from tests.yelp_mock import make_yelp_files


def test_posts_are_bucketed_by_week_or_by_month():
    df = pd.DataFrame({"timestamp": ["2016-03-02 10:00", "2016-03-31 23:59", "2016-04-01 00:01"]})
    weeks = [x.strftime("%Y-%m-%d") for x in add_week(df)["week"]]
    months = [x.strftime("%Y-%m-%d") for x in add_week(df, period="M")["week"]]
    assert weeks == ["2016-02-29", "2016-03-28", "2016-03-28"]
    assert months == ["2016-03-01", "2016-03-01", "2016-04-01"]


def test_the_period_comes_from_the_config():
    assert period_code(load_config()) == "W"
    assert period_code(load_config(ROOT / "config" / "yelp.yaml")) == "M"


def test_monthly_distribution_has_one_row_per_month_including_empty_ones():
    cfg = load_config(ROOT / "config" / "yelp.yaml")
    d = pd.DataFrame({"brand": ["A"] * 4, "week": pd.to_datetime(["2016-01-01", "2016-01-01", "2016-02-01", "2016-04-01"]),
                      "pred_label": ["positive", "negative", "positive", "negative"]})
    out = weekly_distribution(d, "A", cfg=cfg)
    assert [x.strftime("%Y-%m") for x in out.index] == ["2016-01", "2016-02", "2016-03", "2016-04"]
    assert out["n"].tolist() == [2, 1, 0, 1] and out.loc["2016-01-01", "negative"] == 50.0


def test_period_dates_read_naturally():
    assert _p("2016-10-10", "week") == "10 Oct 2016" and _p("2016-10-01", "month") == "Oct 2016"


def test_a_monthly_summary_never_says_week(tmp_path):
    from src.insights.facts import build_facts
    from src.pipeline import run_all

    cfg = copy.deepcopy(load_config(ROOT / "config" / "yelp.yaml"))
    for key, sub in [("raw", "raw"), ("interim", "interim"), ("processed", "processed"), ("external", "ext"),
                     ("models", "models"), ("reports", "reports")]:
        cfg["paths"][key] = str(tmp_path / sub)
    cfg["paths"]["db"] = str(tmp_path / "t.db")
    cfg["data"]["csv_path"] = str(tmp_path / "yelp_posts.csv")
    folder = make_yelp_files(tmp_path / "y", weeks=150, per_week=60, drift_week=100)
    ya.build(folder, ["Chipotle Mexican Grill:Chipotle", "Starbucks", "McDonald's"], salt=b"p" * 16).to_csv(cfg["data"]["csv_path"], index=False)
    run_all(cfg)

    facts = build_facts("Starbucks", cfg)
    assert facts["method"]["unit"] == "month"
    for focus in ("overview", "drift", "bots", "models"):
        d = template_summary(facts, focus)
        text = " ".join([d["headline"], d["summary"], *d["key_points"], *d["watch_outs"], *d["next_steps"]]).lower()
        assert "week" not in text, (focus, text)
    assert "month" in template_summary(facts, "drift")["summary"].lower() or "month" in " ".join(template_summary(facts, "drift")["key_points"]).lower()


def test_the_weekly_demo_text_is_unchanged():
    from src.insights.facts import build_facts
    d = template_summary(build_facts("Nova"), "overview")
    text = " ".join([d["headline"], d["summary"], *d["key_points"]])
    assert "week" in text and "month" not in text
