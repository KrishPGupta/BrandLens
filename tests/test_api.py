import copy

import pytest
from fastapi.testclient import TestClient

from src.auth import store
from src.config import load_config, resolve

pytestmark = pytest.mark.skipif(not resolve(load_config(), "db").exists(), reason="run the pipeline first")


@pytest.fixture
def c(tmp_path, monkeypatch):
    """A client signed in as a platform admin, with accounts kept in a throwaway database."""
    import api.auth as auth
    import api.compare as compare
    from api.main import app
    cfg = copy.deepcopy(auth.CFG)
    cfg["paths"]["auth_db"] = str(tmp_path / "auth.db")
    monkeypatch.setattr(auth, "CFG", cfg)
    monkeypatch.setattr(compare, "CFG", cfg)
    store.create_user("root@example.com", "correct horse battery", "platform_admin", [], "Owner", cfg)
    client = TestClient(app)
    assert client.post("/api/auth/login", json={"email": "root@example.com", "password": "correct horse battery"}).status_code == 200
    return client


def test_health_and_brands(c):
    assert c.get("/api/health").json()["status"] == "ok"
    assert "Nova" in c.get("/api/brands").json()["brands"]


def test_nova_trend_has_flags(c):
    weeks = c.get("/api/brands/Nova/trend").json()["weeks"]
    assert len(weeks) == 26 and any(w["flag"] for w in weeks)


def test_case_insensitive_and_unknown_brand(c):
    assert c.get("/api/brands/nova/overview").status_code == 200
    assert c.get("/api/brands/Nope/overview").status_code == 404


def test_predict(c):
    r = c.post("/api/predict", json={"texts": ["Nova is amazing honestly", "Pulse support was terrible today"]})
    labels = [x["label"] for x in r.json()["results"]]
    assert labels == ["positive", "negative"]


def test_bot_filtering_removes_posts(c):
    assert c.get("/api/brands/Nova/bot-filtering").json()["removed_pct"] > 5
