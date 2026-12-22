import copy

import pandas as pd
import pytest
import yaml

from src.config import ROOT, load_config
from src.data import yelp_adapter as ya
from tests.yelp_mock import make_yelp_files

BRANDS = ["Chipotle Mexican Grill:Chipotle", "Starbucks", "McDonald's"]


@pytest.fixture(scope="module")
def yelp_dir(tmp_path_factory):
    return make_yelp_files(tmp_path_factory.mktemp("yelp"))


def test_field_is_read_without_parsing_the_line():
    line = '{"review_id":"r1","user_id":"u1","business_id":"abc123","stars":4.0}'
    assert ya._field(line, "business_id") == "abc123" and ya._field(line, "missing") is None


def test_stars_become_three_labels():
    assert [ya.stars_to_label(s) for s in (1, 2, 3, 4, 5)] == ["negative", "negative", "neutral", "positive", "positive"]


def test_build_maps_reviews_to_the_pipeline_columns(yelp_dir):
    df = ya.build(yelp_dir, BRANDS, salt=b"x" * 16)
    assert list(df.columns) == ya.COLUMNS
    assert set(df["brand"]) == {"Chipotle", "Starbucks", "McDonald's"}            # other businesses are left out
    assert set(df["label"]) == {"negative", "neutral", "positive"}
    assert df["post_id"].tolist() == list(range(len(df))) and df["timestamp"].is_monotonic_increasing
    assert (df["account_age_days"] >= 1).all() and df["followers"].ge(0).all()
    assert "\n" not in "".join(df["text"])                                         # one line per review
    assert not df["user_id"].str.startswith("U").any()                             # raw reviewer ids never leave this step


def test_dates_and_the_per_brand_cap_are_respected(yelp_dir):
    df = ya.build(yelp_dir, BRANDS, start="2016-06-01", end="2016-12-31", max_per_brand=300)
    assert df["timestamp"].min() >= pd.Timestamp("2016-06-01") and df["timestamp"].max() < pd.Timestamp("2017-01-01")
    assert df.groupby("brand").size().max() <= 300


def test_an_unknown_chain_stops_with_a_helpful_message(yelp_dir):
    with pytest.raises(SystemExit) as e:
        ya.build(yelp_dir, ["No Such Chain"])
    assert "--list-brands" in str(e.value)


def test_labels_that_break_web_addresses_are_refused():
    with pytest.raises(ValueError):
        ya.parse_brands(["Procter & Gamble"])
    assert ya.parse_brands(["Procter & Gamble:P and G"])["procter & gamble"][1] == "P and G"


def test_list_brands_ranks_chains_by_reviews(yelp_dir, capsys):
    ya.list_brands(ya._find(yelp_dir, "business"), top=3)
    out = capsys.readouterr().out
    assert out.splitlines()[1].startswith(("Chipotle", "McDonald", "Starbucks")) and "2000" in out


def test_the_config_can_be_chosen_with_an_environment_variable(monkeypatch):
    monkeypatch.delenv("BRANDLENS_CONFIG", raising=False)
    assert load_config()["data"]["source"] == "synthetic"
    monkeypatch.setenv("BRANDLENS_CONFIG", "config/yelp.yaml")
    cfg = load_config()
    assert cfg["data"]["source"] == "csv" and cfg["bot"]["enabled"] is False and cfg["paths"]["db"].startswith("data/yelp")


def test_the_adapter_refuses_to_run_against_the_demo_config(yelp_dir, monkeypatch):
    monkeypatch.delenv("BRANDLENS_CONFIG", raising=False)
    with pytest.raises(SystemExit) as e:
        ya.main(["--yelp-dir", str(yelp_dir), "--brands", "Starbucks"])
    assert "BRANDLENS_CONFIG" in str(e.value)


def test_real_data_runs_through_the_whole_pipeline_with_the_bot_filter_off(yelp_dir, tmp_path):
    from src.insights.facts import build_facts
    from src.insights.summarize import template_summary
    from src.pipeline import run_all
    from src.storage import db

    cfg = load_config(ROOT / "config" / "yelp.yaml")
    cfg = copy.deepcopy(cfg)
    for key, sub in [("raw", "raw"), ("interim", "interim"), ("processed", "processed"), ("external", "ext"),
                     ("models", "models"), ("reports", "reports")]:
        cfg["paths"][key] = str(tmp_path / sub)
    cfg["paths"]["db"] = str(tmp_path / "t.db")
    cfg["data"]["csv_path"] = str(tmp_path / "yelp_posts.csv")
    long_dir = make_yelp_files(tmp_path / "long", weeks=150, per_week=80, drift_week=100)      # about 35 months: enough for monthly periods
    ya.build(long_dir, BRANDS, salt=b"y" * 16).to_csv(cfg["data"]["csv_path"], index=False)

    run_all(cfg)

    weekly = db.load_results("weekly_drift", cfg)
    assert set(weekly["brand"]) == set(cfg["brands"])
    star = weekly[weekly["brand"] == "Starbucks"]
    assert star["flag"].astype(bool).iloc[-8:].all(), "the injected drop in Starbucks reviews should be flagged"
    assert weekly[weekly["brand"] == "Chipotle"]["flag"].astype(bool).sum() <= 3
    stats = dict(db.load_results("bot_stats", cfg).values)
    assert stats["removed_posts"] == "0" and stats["flagged_accounts"] == "0"
    assert not db.load_results("predictions", cfg)["is_bot_pred"].astype(bool).any()

    facts = build_facts("Starbucks", cfg)
    assert facts["bots"]["enabled"] is False and facts["data_is_synthetic"] is False
    bots = template_summary(facts, "bots")
    assert "switched off" in bots["headline"] and bots["locked"] == []
    overview = template_summary(facts, "overview")
    assert "switched off" in " ".join(overview["key_points"]) and "demo dataset" not in " ".join(overview["watch_outs"])
