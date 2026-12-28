"""Signing in with a Vault account, to report and vote.

The person logs in on the vault viewer (`me_url`), which hands back a contributor token: it proves a code, a
role and whether the account is new, and opens nothing in the vault. This site never sees a passphrase, an
owner key, a username or an account id. The token lives in the visitor's own cookie, unreadable by scripts;
nothing is stored here. pocket-nutrition-api checks the token again on every report, vote and read: what this
site shows or hides is a courtesy, never the protection.
"""
from __future__ import annotations

import base64
import json
import re
import secrets
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import HTTPException, Request
from starlette.responses import Response

from app.config import settings

# The __Host- prefix: the browser accepts these over https only, and no other subdomain can set them.
SESSION_COOKIE = "__Host-contributor"
SIGNIN_COOKIE = "__Host-signin"
HOME = "/ui/ingredients"
_SIGNIN_MINUTES = 15
_TOKEN = re.compile(r"pnc_[A-Za-z0-9_-]{20,128}")
_TIMEOUT_S = 5.0


@dataclass(frozen=True)
class Session:
    token: str
    # As the vault said at sign-in: shows or hides the link to the reports, nothing more.
    is_moderator: bool


@dataclass(frozen=True)
class ApiAnswer:
    """`error` is None when the API accepted; otherwise its stable code, or "unreachable"."""

    body: Any = None
    error: str | None = None
    retry_after_s: int | None = None

    @property
    def is_ok(self) -> bool:
        return self.error is None


def safe_next(target: str) -> str:
    """A path of this site, or the home page. A backslash is refused too: browsers read "/\\" as "//"."""
    is_local = target.startswith("/") and not target.startswith("//") and "\\" not in target and target.isprintable()
    return target if is_local else HOME


def _encode(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def _decode(raw: str | None) -> dict:
    try:
        data = json.loads(base64.urlsafe_b64decode((raw or "") + "=" * (-len(raw or "") % 4)))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def current_session(request: Request) -> Session | None:
    data = _decode(request.cookies.get(SESSION_COOKIE))
    token = data.get("token")
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        return None
    return Session(token=token, is_moderator=data.get("moderator") is True)


def open_session(response: Response, token: str, is_moderator: bool) -> None:
    response.set_cookie(
        SESSION_COOKIE, _encode({"token": token, "moderator": is_moderator}),
        max_age=settings.contributor_session_s, path="/", secure=True, httponly=True, samesite="lax",
    )


def close_session(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")


def start_signin(response: Response, next_path: str) -> str:
    """Remember where to come back to, and the state that ties the answer to this browser."""
    state = secrets.token_urlsafe(32)
    # SameSite=None: the answer is a POST from the viewer, which a self-hoster may run on another domain. The
    # cookie opens nothing by itself.
    response.set_cookie(
        SIGNIN_COOKIE, _encode({"state": state, "next": safe_next(next_path)}),
        max_age=_SIGNIN_MINUTES * 60, path="/", secure=True, httponly=True, samesite="none",
    )
    return state


def finish_signin(request: Request, state: str) -> str | None:
    """The path to go back to, or None when this browser did not ask for this sign-in."""
    data = _decode(request.cookies.get(SIGNIN_COOKIE))
    expected = data.get("state")
    if not isinstance(expected, str) or not secrets.compare_digest(expected.encode(), state.encode()):
        return None
    return safe_next(str(data.get("next", HOME)))


def forget_signin(response: Response) -> None:
    response.delete_cookie(SIGNIN_COOKIE, path="/", secure=True, httponly=True, samesite="none")


async def ask_vault(token: str) -> ApiAnswer:
    """What the token proves: `{"code", "role", "is_new"}`."""
    if not _TOKEN.fullmatch(token):
        return ApiAnswer(error="invalid_token")
    return await _send("GET", f"{settings.vault_url.rstrip('/')}/v1/contributor", token)


async def revoke(token: str) -> None:
    """Best effort: the token ends by itself within the hour."""
    await _send("DELETE", f"{settings.vault_url.rstrip('/')}/v1/contributor", token)


async def call_api(method: str, path: str, session: Session, **kwargs: Any) -> ApiAnswer:
    return await _send(method, f"{settings.api_url}{path}", session.token,
                       {"X-Vault-Url": settings.vault_url}, **kwargs)


async def _send(method: str, url: str, token: str, headers: dict | None = None, **kwargs: Any) -> ApiAnswer:
    try:
        async with httpx.AsyncClient(follow_redirects=False) as client:
            resp = await client.request(
                method, url, headers={"Authorization": f"Bearer {token}", **(headers or {})}, timeout=_TIMEOUT_S, **kwargs,
            )
        body = resp.json() if resp.content else None
    except (httpx.HTTPError, ValueError):
        return ApiAnswer(error="unreachable")
    if resp.is_success:
        return ApiAnswer(body=body)
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, str):
        error = "invalid_token" if resp.status_code == 401 else "unreachable"
    retry_after = resp.headers.get("Retry-After", "")
    return ApiAnswer(error=error, retry_after_s=int(retry_after) if retry_after.isdigit() else None)


def signin_path(request: Request) -> str:
    """The link that signs in and comes back to the page on screen (htmx sends its address)."""
    here = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if request.headers.get("HX-Request"):
        try:
            here = httpx.URL(request.headers.get("HX-Current-URL", HOME)).raw_path.decode("ascii")
        except httpx.InvalidURL:
            here = HOME
    return f"/ui/signin?next={quote(safe_next(here), safe='/')}"


def session_context(request: Request) -> dict[str, Any]:
    """Jinja context processor."""
    session = current_session(request)
    return {
        "is_signed_in": session is not None,
        "is_moderator": session is not None and session.is_moderator,
        "signin_path": signin_path(request),
    }


def require_same_site(request: Request) -> None:
    """Refuses a post another site sent for the visitor. Browsers always say where a request comes from; a client
    that says nothing carries no visitor's cookie."""
    if request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
        raise HTTPException(status_code=403)


def refusal_message(answer: ApiAnswer, t: dict[str, str], fallback_key: str) -> str:
    if answer.error == "quota_exceeded":
        minutes = -(-(answer.retry_after_s or 0) // 60)
        if minutes > 90:
            return t["refused_quota_hours"] % -(-minutes // 60)
        return t["refused_quota_minutes"] % max(1, minutes)
    keys = {
        "account_required": "refused_signed_out", "invalid_token": "refused_signed_out",
        "account_blocked": "refused_blocked", "moderator_required": "refused_moderator",
    }
    return t[keys.get(answer.error or "", fallback_key)]


REFUSED_STATUS = {
    "account_required": 401, "invalid_token": 401, "account_blocked": 403, "vault_not_trusted": 403,
    "moderator_required": 403, "quota_exceeded": 429,
}


def is_signed_out(answer: ApiAnswer) -> bool:
    return answer.error in ("account_required", "invalid_token")
