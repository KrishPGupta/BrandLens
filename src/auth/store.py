"""Accounts and sessions for brand admins.
Kept in its own SQLite file so rebuilding the analytics database never touches logins."""
import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from src.config import ROOT, load_config

MIN_PASSWORD = 10
ROLES = ("platform_admin", "brand_admin")
_N, _R, _P = 2 ** 15, 8, 1                     # scrypt cost: about 100 ms and 32 MB per check

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL, role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS user_brands (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, brand TEXT NOT NULL, PRIMARY KEY (user_id, brand));
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS login_attempts (email TEXT NOT NULL, at TEXT NOT NULL);
"""


class Throttled(Exception):
    """Too many failed sign-in attempts for this email."""


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def _norm(email):
    return (email or "").strip().lower()


def _db(cfg=None):
    cfg = cfg or load_config()
    path = ROOT / cfg.get("paths", {}).get("auth_db", "data/auth.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


# ---------------------------------------------------------------- passwords
def validate_password(password, email=""):
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Use at least {MIN_PASSWORD} characters.")
    if len(password) > 128:
        raise ValueError("Use at most 128 characters.")
    if email and password.lower() == _norm(email):
        raise ValueError("The password must not be the email address.")


def hash_password(password):
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=2 ** 26, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${dk.hex()}"


def verify_password(password, stored):
    try:
        _, n, r, p, salt, expected = stored.split("$")
        dk = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                            maxmem=2 ** 26, dklen=32)
        return hmac.compare_digest(dk.hex(), expected)
    except Exception:
        return False


_DUMMY = None


def _dummy_hash():
    """Checked when the email is unknown, so unknown and known emails take the same time."""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password(secrets.token_urlsafe(12))
    return _DUMMY


# ---------------------------------------------------------------- users
def _user(conn, row):
    brands = [r["brand"] for r in conn.execute("SELECT brand FROM user_brands WHERE user_id = ? ORDER BY brand", (row["id"],))]
    return {"id": row["id"], "email": row["email"], "name": row["name"], "role": row["role"],
            "brands": brands, "active": bool(row["active"])}


def can_access(user, brand):
    return user["role"] == "platform_admin" or (brand or "").lower() in {b.lower() for b in user["brands"]}


def check_account(email, role, brands, cfg=None):
    """Validate everything except the password, so a typo is caught before anyone types one."""
    cfg = cfg or load_config()
    email = _norm(email)
    if "@" not in email or "." not in email.split("@")[-1]:
        raise ValueError("Enter a valid email address.")
    if role not in ROLES:
        raise ValueError(f"Role must be one of {ROLES}.")
    known = {b.lower(): b for b in cfg["brands"]}
    try:
        chosen = sorted({known[b.lower()] for b in brands})
    except KeyError as e:
        raise ValueError(f"Unknown brand {e}. Known brands: {cfg['brands']}") from None
    if role == "brand_admin" and not chosen:
        raise ValueError("A brand admin needs at least one brand.")
    with closing(_db(cfg)) as conn:
        if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            raise ValueError("An account with that email already exists.")
    return email, chosen


def create_user(email, password, role="brand_admin", brands=(), name="", cfg=None):
    cfg = cfg or load_config()
    email, chosen = check_account(email, role, brands, cfg)
    validate_password(password, email)
    try:
        with closing(_db(cfg)) as conn, conn:
            cur = conn.execute("INSERT INTO users(email, name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
                               (email, name.strip(), hash_password(password), role, _iso(_now())))
            for b in chosen:
                conn.execute("INSERT INTO user_brands(user_id, brand) VALUES (?,?)", (cur.lastrowid, b))
            return _user(conn, conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone())
    except sqlite3.IntegrityError:
        raise ValueError("An account with that email already exists.") from None


def list_users(cfg=None):
    with closing(_db(cfg)) as conn:
        return [_user(conn, r) for r in conn.execute("SELECT * FROM users ORDER BY email")]


def set_password(email, password, cfg=None):
    validate_password(password, email)
    with closing(_db(cfg)) as conn, conn:
        cur = conn.execute("UPDATE users SET password_hash = ? WHERE email = ?", (hash_password(password), _norm(email)))
        if not cur.rowcount:
            raise ValueError("No account with that email.")
        conn.execute("DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE email = ?)", (_norm(email),))


def set_active(email, active, cfg=None):
    with closing(_db(cfg)) as conn, conn:
        cur = conn.execute("UPDATE users SET active = ? WHERE email = ?", (int(active), _norm(email)))
        if not cur.rowcount:
            raise ValueError("No account with that email.")
        if not active:
            conn.execute("DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE email = ?)", (_norm(email),))


# ---------------------------------------------------------------- sign-in
def authenticate(email, password, cfg=None):
    """Return the user dict, or None for a wrong email or password. Raises Throttled after repeated failures."""
    cfg = cfg or load_config()
    email = _norm(email)
    limit = int(cfg.get("auth", {}).get("max_failed_logins", 5))
    with closing(_db(cfg)) as conn, conn:
        conn.execute("DELETE FROM login_attempts WHERE at < ?", (_iso(_now() - timedelta(minutes=15)),))
        if conn.execute("SELECT COUNT(*) FROM login_attempts WHERE email = ?", (email,)).fetchone()[0] >= limit:
            raise Throttled()
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        ok = verify_password(password, row["password_hash"] if row else _dummy_hash())
        if not (ok and row and row["active"]):
            conn.execute("INSERT INTO login_attempts(email, at) VALUES (?,?)", (email, _iso(_now())))
            return None
        conn.execute("DELETE FROM login_attempts WHERE email = ?", (email,))
        return _user(conn, row)


# ---------------------------------------------------------------- sessions (the browser holds a random token; only its hash is stored)
def _th(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id, hours, cfg=None):
    token = secrets.token_urlsafe(32)
    now = _now()
    with closing(_db(cfg)) as conn, conn:
        conn.execute("INSERT INTO sessions(token_hash, user_id, expires_at, created_at) VALUES (?,?,?,?)",
                     (_th(token), user_id, _iso(now + timedelta(hours=hours)), _iso(now)))
    return token


def user_for_token(token, cfg=None):
    with closing(_db(cfg)) as conn, conn:
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (_iso(_now()),))
        row = conn.execute("SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
                           "WHERE s.token_hash = ? AND u.active = 1", (_th(token),)).fetchone()
        return _user(conn, row) if row else None


def delete_session(token, cfg=None):
    with closing(_db(cfg)) as conn, conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_th(token),))
