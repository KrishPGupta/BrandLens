"""Sign-in, sign-out, and the rule every API route follows: nobody gets in without an account,
and a brand admin only reaches the brands on their account."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from src.auth import store
from src.config import load_config
from src.storage import db

CFG = load_config()
COOKIE = "brandlens_session"
router = APIRouter()


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    user = store.user_for_token(token, CFG) if token else None
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user


def _post_brand(post_id):
    try:
        df = db.query("SELECT brand FROM explanations WHERE post_id = ? LIMIT 1", (post_id,), CFG)
    except Exception:
        return None
    return None if df.empty else str(df["brand"].iloc[0])


def authorize(request: Request, user: dict = Depends(current_user)):
    """Applied to every protected route. Brand routes name the brand in the path (/api/brands/{brand}/...)
    or in a ?brand= query parameter; anything else that exposes several brands is for platform admins."""
    if user["role"] == "platform_admin":
        return user
    path = request.url.path
    brands = [request.path_params["brand"]] if "brand" in request.path_params else request.query_params.getlist("brand")
    if path == "/api/summary":
        raise HTTPException(403, "Only platform admins can see all brands at once.")
    if path == "/api/alerts" and not brands:
        raise HTTPException(403, "Name one of your brands.")
    if path.startswith("/api/explanations/"):
        owner = _post_brand(request.path_params.get("post_id"))
        if owner is None:
            raise HTTPException(404, "Not found.")
        brands = [owner]
    for b in brands:
        if not store.can_access(user, b):
            raise HTTPException(403, "You do not have access to that brand.")
    return user


@router.post("/api/auth/login", tags=["auth"])
def login(req: LoginRequest, response: Response):
    try:
        user = store.authenticate(req.email, req.password, CFG)
    except store.Throttled:
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")
    if not user:
        raise HTTPException(401, "Invalid email or password.")
    hours = int(CFG.get("auth", {}).get("session_hours", 12))
    token = store.create_session(user["id"], hours, CFG)
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", path="/", max_age=hours * 3600,
                        secure=bool(CFG.get("auth", {}).get("cookie_secure", False)))
    return {"user": user}


@router.post("/api/auth/logout", tags=["auth"])
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        store.delete_session(token, CFG)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/api/auth/me", tags=["auth"])
def me(user: dict = Depends(current_user)):
    return {"user": user}
