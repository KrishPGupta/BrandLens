import copy

import pytest

from src.config import load_config, resolve
from src.insights import summarize
from src.insights.checks import (Locked, Overstated, Reversed, Ungrounded, _allowed_numbers, check_covers, check_direction,
                                 check_grounded, check_locked, check_tone, focus_facts)
from src.insights.facts import build_facts

pytestmark = pytest.mark.skipif(not resolve(load_config(), "db").exists(), reason="run the pipeline first")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(summarize, "_ollama_ready", lambda icfg: False)
    summarize._cache.clear()


def _use_ai(monkeypatch, responder):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setattr(summarize, "_llm", responder)


@pytest.mark.parametrize("brand", ["Nova", "Pulse", "Zenith"])
@pytest.mark.parametrize("focus", ["overview", "drift", "bots", "models"])
def test_rule_based_text_passes_every_check_with_its_own_page_facts(brand, focus):
    f = build_facts(brand)
    draft = summarize.template_summary(f, focus)
    check_grounded(draft, focus_facts(f, focus))
    check_covers(draft, draft)
    check_direction(draft, draft)
    check_tone(draft, draft)
    check_locked(draft, {})


def test_a_flipped_rise_is_rejected():
    f = build_facts("Nova")
    draft = summarize.template_summary(f, "overview")
    assert "a rise of" in draft["summary"]
    flipped = {**draft, "summary": draft["summary"].replace("a rise of", "a fall of")}
    with pytest.raises(Reversed):
        check_direction(flipped, draft)


def test_a_models_summary_cannot_use_another_pages_numbers():
    f = build_facts("Nova")
    other = f["drift"]["latest_week"]["negative"]
    draft = summarize.template_summary(f, "models")
    borrowed = {**draft, "summary": f"Both models match, but the latest week shows negative sentiment at {other}%."}
    check_grounded(borrowed, f)                       # allowed when all facts are visible...
    with pytest.raises(Ungrounded):
        check_grounded(borrowed, focus_facts(f, "models"))      # ...rejected with the Models page's facts


def test_the_draft_names_the_direction_of_every_change():
    f = build_facts("Nova")
    swapped = copy.deepcopy(f)
    d = swapped["drift"]
    for k in ("negative", "positive"):
        d["baseline"][k], d["recent"][k] = d["recent"][k], d["baseline"][k]
    text = summarize.template_summary(swapped, "overview")["summary"]
    assert "a fall of" in text and "rose from" in text


@pytest.mark.parametrize("focus", ["overview", "bots"])
def test_the_bot_effect_sentence_is_written_by_rules_and_appended_unchanged(monkeypatch, focus):
    f = build_facts("Nova")
    draft = summarize.template_summary(f, focus)
    locked = draft["locked"]
    assert len(locked) == 1 and "Removing them raised" in locked[0]
    seen = {}

    def ai(fx, fc, cfg, provider, ai_draft):
        seen["facts"], seen["draft"] = fx, ai_draft
        return {k: v for k, v in ai_draft.items()}            # a faithful rewrite of what the AI was shown

    _use_ai(monkeypatch, ai)
    out = summarize.get_summary(f, focus)
    assert out["source"] == "llm"
    assert locked[0] in out["key_points"]                      # appended exactly as written by the rules
    assert "window" not in seen["facts"]["bots"]               # the model never saw the with/without-bots figures
    assert locked[0] not in " ".join([seen["draft"]["summary"], *seen["draft"]["key_points"]])
    assert "locked" not in out


def test_the_ai_cannot_state_the_bot_effect_itself(monkeypatch):
    f = build_facts("Nova")
    w = f["bots"]["window"]
    hidden = _allowed_numbers({k: v for k, v in focus_facts(f, "overview").items() if k != "bots"} | {"bots": {k: v for k, v in f["bots"].items() if k != "window"}})
    n = w["negative_before_filtering"]
    if any(abs(n - v) <= 0.06 for v in hidden):
        pytest.skip("that figure also appears elsewhere in the facts")
    ai_draft = summarize._without_locked(summarize.template_summary(f, "overview"))

    def ai(fx, fc, cfg, provider, d):
        return {**ai_draft, "summary": f"Removing the bots lowered the negative share to {n}%."}

    _use_ai(monkeypatch, ai)
    out = summarize.get_summary(f, "overview")
    assert out["source"] == "template" and "not in the data" in out["note"] and not summarize._cache


def test_dramatic_words_are_rejected_unless_the_draft_uses_them():
    f = build_facts("Pulse")
    draft = summarize.template_summary(f, "overview")
    dramatic = {**draft, "summary": draft["summary"] + " This is a significant improvement."}
    with pytest.raises(Overstated):
        check_tone(dramatic, draft)
    check_tone(draft, draft)


def test_provider_none_means_rule_based_only(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    assert summarize._provider({"insights": {"provider": "none"}}) is None
    assert summarize._provider({"insights": {"provider": "auto"}}) == "anthropic"


@pytest.mark.parametrize("sentence", [
    "However, the percentage of negative posts has decreased by 3.0 points due to the removal of suspected bot accounts.",
    "Bots now make up 9.8% of posts, and their presence is pulling the negative share down.",
    "The removal of suspected bot accounts has decreased the negative share.",
])
def test_the_ai_may_not_describe_what_the_bots_do_to_sentiment(sentence):
    f = build_facts("Pulse")
    draft = summarize.template_summary(f, "overview")
    ai = {**summarize._without_locked(draft), "summary": sentence}
    with pytest.raises(Locked):
        check_locked(ai, draft)


def test_plain_bot_facts_are_still_allowed():
    f = build_facts("Pulse")
    draft = summarize.template_summary(f, "overview")
    ai = {**summarize._without_locked(draft), "summary": "About 9.8% of posts came from suspected bot accounts and were set aside. Sentiment is steady."}
    check_locked(ai, draft)


def test_a_figure_the_draft_uses_in_both_directions_is_not_flagged_against_itself():
    f = copy.deepcopy(build_facts("Nova"))
    d = f["drift"]
    d["baseline"].update(negative=30.7, positive=46.6)
    d["recent"].update(negative=29.3, positive=48.4)
    w = f["bots"]["window"]
    w["negative_before_filtering"], w["negative_after_filtering"] = 27.9, 29.3
    draft = summarize.template_summary(f, "overview")
    check_direction(draft, draft)                              # 29.3 appears with a fall and with a rise
    only_ambiguous = {**draft, "summary": "Negative posts averaged 29.3% in that period, an increase."}
    check_direction(only_ambiguous, draft)                     # an ambiguous figure alone is skipped, not guessed
    flipped = {**draft, "summary": draft["summary"].replace("a fall of", "a rise of")}
    with pytest.raises(Reversed):
        check_direction(flipped, draft)                        # still caught through the unambiguous 30.7
    g = build_facts("Nova")
    clean = summarize.template_summary(g, "overview")
    with pytest.raises(Reversed):
        check_direction({**clean, "summary": clean["summary"].replace("a rise of", "a fall of")}, clean)


def test_a_number_on_the_wrong_period_is_rejected():
    from src.insights.checks import Misdated, check_period
    f = build_facts("Nova")
    d = f["drift"]
    ai = {"headline": "h", "key_points": ["k"]}
    wrong = {**ai, "summary": f"This marks a change from the previous week, where negative posts were at {d['recent']['negative']}%."}
    with pytest.raises(Misdated):
        check_period(wrong, f)
    avg = {**ai, "summary": f"The latest week shows negative posts at {d['recent']['negative']}% and positive at {d['latest_week']['positive']}%."}
    with pytest.raises(Misdated):
        check_period(avg, f)
    right = {**ai, "summary": f"The latest week shows {d['latest_week']['negative']}% negative against {d['baseline']['negative']}% before."}
    check_period(right, f)


def test_rule_based_text_never_trips_the_period_check():
    from src.insights.checks import check_period
    for brand in ("Nova", "Pulse", "Zenith"):
        f = build_facts(brand)
        for focus in ("overview", "drift", "bots", "models"):
            check_period(summarize.template_summary(f, focus), focus_facts(f, focus))


@pytest.mark.parametrize("phrase", ["A big change: bots were found.", "This means that 250 accounts were flagged.", "Negative rose due to the filter."])
def test_inference_and_drama_words_are_rejected(phrase):
    f = build_facts("Pulse")
    draft = summarize.template_summary(f, "bots")
    with pytest.raises(Overstated):
        check_tone({**draft, "summary": phrase}, draft)


def test_a_past_alert_with_a_normal_latest_week_passes_the_period_check():
    from src.insights.checks import check_period
    f = copy.deepcopy(build_facts("Nova"))
    f["drift"]["consecutive_flagged_weeks"] = 0
    f["drift"]["latest_week"]["flagged"] = False
    draft = summarize.template_summary(f, "overview")
    assert "latest week is back to normal" in draft["headline"] and draft["summary"].startswith("From the week of")
    check_period(draft, focus_facts(f, "overview"))            # the headline must not merge into the summary's first clause
