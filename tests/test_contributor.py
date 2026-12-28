"""Signing in with a Vault account, what is refused without it, and the moderators' list."""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import contributor, redis_store
from app.config import settings
from app.main import app
from tests.conftest import TOKEN, sign_in

_APPLE = {"id": "apple", "names": {"en": {"name": "apple"}, "fr": {"name": "pomme"}}, "food_group": "fruit", "states": {"raw": {}}}
_CODE = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def client(fake_redis, mock_github_client):
    # https: the browser (and this client) returns the Secure cookies on no other scheme.
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        yield c


@pytest.fixture
def upstream(monkeypatch):
    """Answers the calls to the vault and the API, and records them."""
    calls: list[httpx.Request] = []
    answers: dict[str, httpx.Response] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return answers.get(f"{request.method} {request.url.path}", httpx.Response(404, json={}))

    real = httpx.AsyncClient
    monkeypatch.setattr(contributor.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    return calls, answers


def _start(client, next_path="/ui/ingredients/apple") -> str:
    r = client.get("/ui/signin", params={"next": next_path})
    assert r.status_code == 303
    address, state = r.headers["location"].split("/#dataset-signin=")
    assert address == settings.me_url
    return state


def _vault_says(answers, role="contributor"):
    answers["GET /v1/contributor"] = httpx.Response(200, json={"code": _CODE, "role": role, "is_new": False})


def test_sign_in_comes_back_to_the_page_with_an_unreadable_cookie(client, upstream):
    calls, answers = upstream
    _vault_says(answers)
    state = _start(client)
    r = client.post("/ui/signin/return", data={"token": TOKEN, "state": state})
    assert r.status_code == 303 and r.headers["location"] == "/ui/ingredients/apple"
    session_cookie = next(c for c in r.headers.get_list("set-cookie") if c.startswith(contributor.SESSION_COOKIE + "="))
    assert "HttpOnly" in session_cookie and "Secure" in session_cookie and "SameSite=lax" in session_cookie
    assert str(calls[0].url) == "https://vault.pocketnutrition.org/v1/contributor"
    assert calls[0].headers["authorization"] == f"Bearer {TOKEN}"
    html = client.get("/ui/ingredients").text
    assert "Sign out" in html and "/ui/reports" not in html


def test_an_answer_this_browser_did_not_ask_for_is_refused(client, upstream):
    calls, answers = upstream
    _vault_says(answers)
    assert client.post("/ui/signin/return", data={"token": TOKEN, "state": "x" * 43}).status_code == 400
    state = _start(client)
    assert client.post("/ui/signin/return", data={"token": TOKEN, "state": state[:-1]}).status_code == 400
    # The state serves once: the failed attempt above ended that sign-in.
    assert client.post("/ui/signin/return", data={"token": TOKEN, "state": state}).status_code == 400
    assert calls == []


@pytest.mark.parametrize("token", ["pnv_" + "a" * 43, "", "pnc_short"])
def test_only_a_contributor_token_is_ever_sent_to_the_vault(client, upstream, token):
    calls, _ = upstream
    r = client.post("/ui/signin/return", data={"token": token, "state": _start(client)})
    assert r.status_code == 502 and calls == []
    assert contributor.SESSION_COOKIE not in client.cookies


def test_a_token_the_vault_does_not_know_opens_no_session(client, upstream):
    _, answers = upstream
    answers["GET /v1/contributor"] = httpx.Response(401, json={"detail": "no"})
    assert client.post("/ui/signin/return", data={"token": TOKEN, "state": _start(client)}).status_code == 502
    assert contributor.SESSION_COOKIE not in client.cookies


@pytest.mark.parametrize("target", ["https://evil.example", "//evil.example", "/\\evil.example", "ui", "/ui\r\nX: y"])
def test_sign_in_only_comes_back_to_this_site(target):
    assert contributor.safe_next(target) == "/ui/ingredients"


def test_sign_out_revokes_the_token(client, upstream):
    calls, answers = upstream
    answers["DELETE /v1/contributor"] = httpx.Response(204)
    sign_in(client)
    r = client.post("/ui/signout")
    assert r.status_code == 303
    assert [(c.method, c.url.path) for c in calls] == [("DELETE", "/v1/contributor")]
    assert 'max-age=0' in r.headers["set-cookie"].lower()


@pytest.mark.parametrize("path", ["signout", "ingredients/apple/feedback", "ingredients/apple/mappings/vote",
                                  "ingredients/apple/relationships/vote"])
@pytest.mark.parametrize("origin", ["cross-site", "same-site"])
def test_another_site_cannot_post_for_the_visitor(client, upstream, path, origin):
    calls, _ = upstream
    sign_in(client)
    r = client.post(f"/ui/{path}", data={**_REPORT, **_VOTE}, headers={"Sec-Fetch-Site": origin})
    assert r.status_code == 403 and calls == [] and "set-cookie" not in r.headers


def test_signed_out_the_page_offers_to_sign_in_and_has_no_form(client, fake_redis):
    redis_store.set_ingredient("apple", _APPLE)
    redis_store.set_mapping({"source": "ciqual", "source_id": "13039", "label": "Apple", "canonical_ingredient_id": "apple", "confidence": 1.0})
    html = client.get("/ui/ingredients/apple").text
    assert 'id="feedback-form"' not in html and "mappings/vote" not in html
    assert "/ui/signin?next=/ui/ingredients/apple" in html
    assert "sign in to vote" in html and '<span class="vote-count">0</span>' in html


def test_signed_in_the_form_says_who_reads_it_and_for_how_long(client, fake_redis):
    redis_store.set_ingredient("apple", _APPLE)
    sign_in(client)
    html = client.get("/ui/ingredients/apple").text
    assert 'id="feedback-form"' in html
    assert "Only our team reads your report" in html and "deleted after 12 months" in html


_REPORT = {"category": "other", "code": "free", "comment": "wrong"}
_VOTE = {"source": "ciqual", "source_id": "13039", "cooking_method": "raw", "direction": "up"}


@pytest.mark.parametrize("path,data", [("feedback", _REPORT), ("mappings/vote", _VOTE),
                                       ("relationships/vote", {"cooking_method": "grilled", "direction": "up"})])
def test_without_an_account_nothing_is_sent(client, fake_redis, upstream, path, data):
    calls, _ = upstream
    redis_store.set_ingredient("apple", _APPLE)
    r = client.post(f"/ui/ingredients/apple/{path}", data=data, headers={
        "HX-Request": "true", "HX-Current-URL": "https://testserver/ui/ingredients/apple"})
    assert r.status_code == 401 and calls == []
    assert 'href="/ui/signin?next=/ui/ingredients/apple"' in r.text


def test_a_report_carries_the_token_and_names_the_vault(client, fake_redis, upstream):
    calls, answers = upstream
    answers["POST /feedback"] = httpx.Response(201, json={"status": "received"})
    redis_store.set_ingredient("apple", _APPLE)
    sign_in(client)
    assert client.post("/ui/ingredients/apple/feedback", data=_REPORT).status_code == 200
    assert calls[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert calls[0].headers["x-vault-url"] == "https://vault.pocketnutrition.org"
    assert json.loads(calls[0].content)["comment"] == "wrong"


@pytest.mark.parametrize("status,error,retry_after,said,ends_session", [
    (429, "quota_exceeded", "61", "Try again in 2 min.", False),
    (429, "quota_exceeded", "86400", "Try again in 24 h.", False),
    (403, "account_blocked", None, "can no longer send", False),
    (401, "invalid_token", None, "Your session has ended.", True),
    (503, "vault_unavailable", None, "please try again", False),
])
def test_a_refusal_is_said_plainly(client, fake_redis, upstream, status, error, retry_after, said, ends_session):
    _, answers = upstream
    refused = httpx.Response(status, json={"error": error, "message": "x"}, headers={"Retry-After": retry_after} if retry_after else {})
    answers["POST /feedback"] = answers["POST /mappings/vote"] = refused
    redis_store.set_ingredient("apple", _APPLE)
    for path, data in (("feedback", _REPORT), ("mappings/vote", _VOTE)):
        sign_in(client)
        r = client.post(f"/ui/ingredients/apple/{path}", data=data)
        assert said in r.text and r.status_code in (401, 403, 429, 502)
        assert ("max-age=0" in r.headers.get("set-cookie", "").lower()) is ends_session


def test_moderators_read_the_reports_with_the_code_of_each_sender(client, fake_redis, upstream):
    calls, answers = upstream
    redis_store.set_ingredient("apple", _APPLE)
    answers["GET /feedback"] = httpx.Response(200, json={"total": 51, "reports": [
        {"id": 1, "name": "pomme", "ingredientId": "apple", "contributorCode": _CODE, "createdAt": "2026-12-27T10:00:00Z",
         "corrections": [{"category": "measures", "code": "reference_weight", "value": "160", "unit": "g"}],
         "comment": "<script>alert(1)</script>", "sourceSurface": "ios"},
        {"id": 2, "name": "EAN 123", "ingredientId": None, "contributorCode": None, "createdAt": "2026-12-01T10:00:00Z",
         "corrections": [], "comment": "missing", "sourceSurface": "android"},
    ]})
    sign_in(client, moderator=True)
    r = client.get("/ui/reports")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert _CODE in r.text and "160 g" in r.text and "Reference weight" in r.text and "no account" in r.text
    assert "<script>alert(1)" not in r.text
    assert 'href="/ui/reports?page=2"' in r.text
    client.get("/ui/reports?page=2")
    assert calls[-1].url.params["offset"] == "50" and calls[-1].url.params["limit"] == "50"
    assert "ingredientId" not in calls[-1].url.params


def test_the_role_cookie_alone_opens_nothing(client, upstream):
    """Someone can write "moderator" in their own cookie: the API still decides."""
    _, answers = upstream
    answers["GET /feedback"] = httpx.Response(403, json={"error": "moderator_required", "message": "x"})
    sign_in(client, moderator=True)
    r = client.get("/ui/reports")
    assert r.status_code == 403 and "Only moderators can read reports." in r.text


def test_reports_ask_to_sign_in(client, upstream):
    calls, _ = upstream
    r = client.get("/ui/reports")
    assert r.status_code == 401 and calls == [] and "/ui/signin?next=/ui/reports" in r.text


@pytest.mark.parametrize("raw", ["", "%%%", "bnVsbA", "W10", "eyJ0b2tlbiI6MX0"])
def test_a_broken_cookie_is_no_session(client, raw):
    client.cookies.set(contributor.SESSION_COOKIE, raw)
    assert client.get("/ui/reports").status_code == 401
