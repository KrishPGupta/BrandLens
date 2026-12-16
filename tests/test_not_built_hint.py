import copy

import pytest
from fastapi import HTTPException

from src.config import load_config, not_built_hint


def test_the_hint_names_the_right_command_for_each_dataset():
    demo = load_config()
    real = copy.deepcopy(demo)
    real["data"]["source"] = "csv"
    assert "src.pipeline" in not_built_hint(demo) and "yelp_adapter" not in not_built_hint(demo)
    assert "yelp_adapter" in not_built_hint(real) and "src.pipeline" in not_built_hint(real)


def test_the_api_returns_the_hint_when_the_database_is_missing(monkeypatch, tmp_path):
    import api.main as m
    cfg = copy.deepcopy(m.CFG)
    cfg["data"]["source"] = "csv"
    cfg["paths"]["db"] = str(tmp_path / "nothing_here.db")
    monkeypatch.setattr(m, "CFG", cfg)
    with pytest.raises(HTTPException) as e:
        m.q("SELECT 1")
    assert e.value.status_code == 503 and "yelp_adapter" in e.value.detail
