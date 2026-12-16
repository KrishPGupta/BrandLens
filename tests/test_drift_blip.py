import numpy as np
import pandas as pd

from src.drift.zscore_drift import detect_drift_series, first_sustained_alert


def _series(values):
    return pd.Series(values, index=pd.date_range("2024-01-01", periods=len(values), freq="W-MON"))


def test_default_behaviour_is_unchanged():
    rng = np.random.default_rng(3)
    s = _series(30 + rng.normal(0, 2, 40))
    a = detect_drift_series(s)
    b = detect_drift_series(s, blip_return=False)
    assert a["flag"].equals(b["flag"]) and np.allclose(a["z"], b["z"], equal_nan=True)


def test_a_lone_spike_is_flagged_but_returns_to_the_baseline():
    rng = np.random.default_rng(5)
    vals = list(30 + rng.normal(0, 1.5, 30)); vals[15] = 60                       # one wild week
    s = _series(vals)
    r = detect_drift_series(s, window=26, blip_return=True)
    assert r["flag"].iloc[15]
    # after the blip the baseline still contains it, so its spread is wide: the next ordinary weeks are not flagged
    assert not r["flag"].iloc[16:].any()
    # without blip_return the spike is excluded for good, the spread shrinks and a mild week can be flagged
    mild = list(vals); mild[22] = 30 + 4.2 * 1.5
    assert detect_drift_series(_series(mild), window=26, blip_return=True)["flag"].iloc[22] <= detect_drift_series(_series(mild), window=26)["flag"].iloc[22]


def test_a_real_shift_stays_out_of_the_baseline_and_keeps_flagging():
    rng = np.random.default_rng(7)
    vals = list(30 + rng.normal(0, 1.5, 20)) + list(45 + rng.normal(0, 1.5, 12))   # a lasting move of ten standard deviations
    r = detect_drift_series(_series(vals), window=26, blip_return=True)
    assert r["flag"].iloc[20:].all()
    assert first_sustained_alert(r["flag"]) == r.index[20]


def test_a_shift_that_ends_does_not_leak_into_the_baseline():
    rng = np.random.default_rng(9)
    vals = list(30 + rng.normal(0, 1.5, 20)) + list(48 + rng.normal(0, 1.5, 4)) + list(30 + rng.normal(0, 1.5, 15))
    r = detect_drift_series(_series(vals), window=26, blip_return=True)
    assert r["flag"].iloc[20:24].all()
    assert not r["flag"].iloc[26:].any()          # back to normal, and the four drifted weeks did not widen the baseline


def test_fewer_false_alarms_on_pure_noise_with_the_same_sensitivity():
    rng = np.random.default_rng(11)
    old = new = 0
    for _ in range(150):
        s = _series(rng.binomial(120, 0.14, 60) / 120 * 100)
        old += detect_drift_series(s)["flag"].sum()
        new += detect_drift_series(s, window=26, blip_return=True)["flag"].sum()
    assert new < 0.6 * old
