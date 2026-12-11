import copy

import pytest
from fastapi.testclient import TestClient

from src.auth import store
from src.config import load_config, resolve

pytestmark = pytest.mark.skipif(not resolve(load_config(), "db").exists(), reason="run the pipeline first")

PASSWORD = "correct horse battery"


@pytest.fixture
def env(tmp_path, monkeypatch):
    """An app whose accounts live in a throwaway database, with one account of each kind."""
    import api.auth as auth
    import api.compare as compare
    from api.main import app
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    try:                                              # the access tests must never wake the local AI model
        from src.insights import summarize
        monkeypatch.setattr(summarize, "_ollama_ready", lambda icfg: False)
    except ImportError:
        pass
    cfg = copy.deepcopy(auth.CFG)
    cfg["paths"]["auth_db"] = str(tmp_path / "auth.db")
    monkeypatch.setattr(auth, "CFG", cfg)
    monkeypatch.setattr(compare, "CFG", cfg)
    store.create_user("nova@example.com", PASSWORD, "brand_admin", ["Nova"], "Nova Admin", cfg)
    store.create_user("duo@example.com", PASSWORD, "brand_admin", ["Nova", "Pulse"], "Two brands", cfg)
    store.create_user("root@example.com", PASSWORD, "platform_admin", [], "Owner", cfg)
    return {"app": app, "cfg": cfg}


def post_ids():
    """One explained post per brand, taken from whatever data is in the database."""
    from src.storage import db
    df = db.query("SELECT brand, MIN(post_id) AS post_id FROM explanations GROUP BY brand")
    ids = {b: int(i) for b, i in zip(df["brand"], df["post_id"])}
    if not {"Nova", "Pulse"} <= set(ids):
        pytest.skip("needs an explained post for both Nova and Pulse")
    return ids


def login(env, email="nova@example.com", password=PASSWORD):
    client = TestClient(env["app"])
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    return client, r


# ------------------------------------------------------------------ passwords and accounts
def test_passwords_are_hashed_salted_and_checked():
    a, b = store.hash_password("a-long-password"), store.hash_password("a-long-password")
    assert a != b and "a-long-password" not in a
    assert store.verify_password("a-long-password", a) and not store.verify_password("wrong", a)
    with pytest.raises(ValueError):
        store.validate_password("short")


def test_account_rules(env):
    cfg = env["cfg"]
    with pytest.raises(ValueError):
        store.create_user("x@example.com", PASSWORD, "brand_admin", ["Nope"], cfg=cfg)        # unknown brand
    with pytest.raises(ValueError):
        store.create_user("x@example.com", PASSWORD, "brand_admin", [], cfg=cfg)              # needs a brand
    with pytest.raises(ValueError):
        store.create_user("NOVA@example.com", PASSWORD, "brand_admin", ["Nova"], cfg=cfg)     # duplicate, any case
    with pytest.raises(ValueError):
        store.create_user("not-an-email", PASSWORD, "brand_admin", ["Nova"], cfg=cfg)


# ------------------------------------------------------------------ signing in and out
def test_login_sets_a_safe_cookie_and_me_works(env):
    client, r = login(env)
    assert r.status_code == 200 and r.json()["user"]["brands"] == ["Nova"]
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "password" not in r.text.lower()
    me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["user"]["email"] == "nova@example.com"


def test_wrong_credentials_give_one_generic_answer(env):
    _, wrong = login(env, password="not the password")
    _, unknown = login(env, email="ghost@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()                                # no way to tell which emails exist


def test_a_disabled_account_cannot_sign_in(env):
    store.set_active("nova@example.com", False, env["cfg"])
    assert login(env)[1].status_code == 401


def test_repeated_failures_are_throttled_even_for_the_right_password(env):
    for _ in range(5):
        assert login(env, password="bad password!")[1].status_code == 401
    assert login(env)[1].status_code == 429


def test_logout_ends_the_session_and_the_old_cookie_is_dead(env):
    client, _ = login(env)
    token = client.cookies.get("brandlens_session")
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    stale = TestClient(env["app"])
    stale.cookies.set("brandlens_session", token)
    assert stale.get("/api/auth/me").status_code == 401


def test_expired_and_forged_sessions_are_rejected(env):
    uid = store.list_users(env["cfg"])[0]["id"]
    expired = store.create_session(uid, -1, env["cfg"])
    client = TestClient(env["app"])
    client.cookies.set("brandlens_session", expired)
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set("brandlens_session", "forged-token")
    assert client.get("/api/auth/me").status_code == 401


def test_changing_a_password_signs_everyone_out(env):
    client, _ = login(env)
    store.set_password("nova@example.com", "a brand new passphrase", env["cfg"])
    assert client.get("/api/auth/me").status_code == 401
    assert login(env, password="a brand new passphrase")[1].status_code == 200


# ------------------------------------------------------------------ deny by default
def _api_operations(app):
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            yield method.upper(), path


def test_every_api_route_needs_a_login_except_the_few_public_ones(env):
    public = {"/api/health", "/api/auth/login", "/api/auth/logout"}
    client = TestClient(env["app"])
    checked = 0
    for method, path in _api_operations(env["app"]):
        if not path.startswith("/api") or path in public:
            continue
        url = path.replace("{brand}", "Nova").replace("{post_id}", "6129")
        r = client.request(method, url, json={"texts": ["x"]} if method == "POST" else None)
        assert r.status_code == 401, f"{method} {path} answered {r.status_code} without a login"
        checked += 1
    assert checked >= 11
    assert client.get("/api/health").status_code == 200


# ------------------------------------------------------------------ who can see which brand
def test_a_brand_admin_reaches_only_their_own_brand(env):
    ids = post_ids()
    client, _ = login(env)
    ok = ["/api/brands/Nova/overview", "/api/brands/nova/trend", "/api/brands/Nova/bot-filtering", "/api/brands/Nova/explanations",
          "/api/brands/Nova/summary", "/api/alerts?brand=Nova", f"/api/explanations/{ids['Nova']}", "/api/models/metrics", "/api/compare"]
    denied = ["/api/brands/Pulse/overview", "/api/brands/pulse/trend", "/api/brands/Pulse/bot-filtering", "/api/brands/Zenith/explanations",
              "/api/brands/Pulse/summary", "/api/alerts", "/api/alerts?brand=Pulse", "/api/alerts?brand=Nova&brand=Pulse",
              f"/api/explanations/{ids['Pulse']}", "/api/summary", "/api/brands/Nova%20/overview"]
    for url in ok:
        assert client.get(url).status_code == 200, url
    for url in denied:
        assert client.get(url).status_code in (403, 404), url
    assert client.get("/api/explanations/999999").status_code == 404


def test_a_two_brand_admin_reaches_both_and_a_platform_admin_everything(env):
    duo, _ = login(env, "duo@example.com")
    assert duo.get("/api/brands/Nova/overview").status_code == 200 and duo.get("/api/brands/Pulse/overview").status_code == 200
    assert duo.get("/api/brands/Zenith/overview").status_code == 403
    ids = post_ids()
    root, _ = login(env, "root@example.com")
    for url in ["/api/summary", "/api/alerts", "/api/brands/Zenith/overview", f"/api/explanations/{ids['Pulse']}"]:
        assert root.get(url).status_code == 200, url


# ------------------------------------------------------------------ the comparison
def test_the_comparison_shows_headline_numbers_for_others_and_nothing_more(env):
    client, _ = login(env)
    body = client.get("/api/compare?brand=Nova").json()
    assert [b["label"] for b in body["brands"]] == ["Nova", "Pulse", "Zenith"] and body["brands"][0]["is_own"]
    own, other = body["brands"][0], body["brands"][1]
    assert "first_sustained_alert" in own and all("flag" in w for w in own["weekly"])
    assert "first_sustained_alert" not in other and all("flag" not in w for w in other["weekly"])
    assert set(body["ranks"]) == {"negative_share", "positive_share", "bot_share", "weeks_flagged"}
    keys = set()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                keys.add(k)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(body)
    assert not keys & {"driver", "tokens", "token", "shap_value", "z_negative", "z_positive", "alerts", "text", "headline", "key_points"}, keys
    assert client.get("/api/compare?brand=Pulse").status_code == 403        # cannot compare "as" another brand


def test_other_brands_can_be_anonymised(env):
    env["cfg"]["compare"] = {"anonymize_others": True}
    client, _ = login(env)
    body = client.get("/api/compare").json()
    assert body["anonymized"] and [b["label"] for b in body["brands"]] == ["Nova", "Brand A", "Brand B"]
    assert "Pulse" not in str(body) and "Zenith" not in str(body)


# ------------------------------------------------------------------ browser rules
def test_cookies_are_allowed_from_the_frontend_origin_only(env):
    client = TestClient(env["app"])
    good = client.options("/api/auth/me", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert good.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert good.headers.get("access-control-allow-credentials") == "true"
    bad = client.options("/api/auth/me", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers
    refused = client.get("/api/brands/Nova/overview", headers={"Origin": "http://localhost:5173"})
    assert refused.status_code == 401 and refused.headers.get("access-control-allow-origin") == "http://localhost:5173"
