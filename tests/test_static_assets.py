"""Static URLs carry their file's content hash, so a deploy reaches visitors at once."""
from __future__ import annotations

import hashlib
import re

import pytest

from app import redis_store
from app.static_assets import CACHE_IMMUTABLE, CACHE_NO_STORE, STATIC_DIR, VERSION_LENGTH, cache_control, static_url

_APPLE = {
    "id": "apple", "names": {"en": {"name": "apple"}, "fr": {"name": "pomme"}}, "food_group": "fruit",
    "states": {"raw": {"portion_g": 167, "density_g_ml": 1.05}},
}
_STATIC_REF = re.compile(r'(?:href|src)="(/static/[^"]*)"')


def _expected_version(path: str) -> str:
    return hashlib.sha256((STATIC_DIR / path).read_bytes()).hexdigest()[:VERSION_LENGTH]


@pytest.mark.parametrize("path", ["community.css", "vendor/site-nav.css", "htmx.min.js", "favicon.svg"])
def test_static_url_appends_the_content_hash(path):
    assert static_url(path) == f"/static/{path}?v={_expected_version(path)}"


def test_static_url_rejects_a_file_that_does_not_exist():
    with pytest.raises(KeyError, match="no file 'missing.css'"):
        static_url("missing.css")


def test_cache_control_trusts_only_the_current_version():
    current = _expected_version("community.css")
    assert cache_control("community.css", f"v={current}".encode()) == CACHE_IMMUTABLE
    assert cache_control("community.css", b"v=0123456789ab") == CACHE_NO_STORE
    assert cache_control("community.css", b"") == CACHE_NO_STORE
    assert cache_control("missing.css", b"v=0123456789ab") == CACHE_NO_STORE


@pytest.mark.parametrize("page", ["/ui/about", "/ui/ingredients", "/ui/stats", "/ui/ingredients/apple", "/nope"])
def test_pages_link_only_versioned_static_files_that_serve_immutably(client, fake_redis, page):
    redis_store.set_ingredient("apple", _APPLE)
    html = client.get(page).text
    refs = _STATIC_REF.findall(html)
    assert refs, f"{page} links no static file"
    for ref in refs:
        assert re.search(rf"\?v=[0-9a-f]{{{VERSION_LENGTH}}}$", ref), f"{page} links {ref} without a version"
        r = client.get(ref)
        assert r.status_code == 200
        assert r.headers["cache-control"] == CACHE_IMMUTABLE
        path = ref.removeprefix("/static/").split("?")[0]
        assert r.content == (STATIC_DIR / path).read_bytes()


def test_unversioned_or_stale_static_requests_are_not_stored(client):
    for url in ("/static/community.css", "/static/community.css?v=0123456789ab"):
        r = client.get(url)
        assert r.status_code == 200
        assert r.headers["cache-control"] == CACHE_NO_STORE


def test_not_modified_responses_keep_the_cache_policy(client):
    url = static_url("community.css")
    etag = client.get(url).headers["etag"]
    r = client.get(url, headers={"If-None-Match": etag})
    assert r.status_code == 304
    assert r.headers["cache-control"] == CACHE_IMMUTABLE


def test_pages_themselves_are_not_given_a_long_cache(client):
    r = client.get("/ui/about")
    assert "max-age" not in r.headers.get("cache-control", "")
