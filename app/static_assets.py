"""Versioned URLs for the files in app/static/.

Cloudflare and browsers keep /static/ files for hours, so a deploy that changed a stylesheet used
to serve new pages with the old one. Every static URL the templates emit now goes through
static_url(), which appends the file's content hash: a changed file gets a new URL, and nothing
needs purging. The files are hashed once, at import; the image never changes them.

A request whose ?v= matches the file it gets may be cached for a year. Any other request (no
version, or a version from another deploy, e.g. during a rolling restart) is not stored, so no
cache can keep a file under a version it does not have. It is no-store rather than no-cache
because Cloudflare's browser cache TTL turns an origin no-cache into max-age=14400 for browsers.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from types import MappingProxyType
from urllib.parse import parse_qs

from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_PREFIX = "/static/"
VERSION_LENGTH = 12
CACHE_IMMUTABLE = "public, max-age=31536000, immutable"
CACHE_NO_STORE = "no-store"


def _hash_files(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()[:VERSION_LENGTH]
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


VERSIONS = MappingProxyType(_hash_files(STATIC_DIR))


def static_url(path: str) -> str:
    """'/static/<path>?v=<content hash>' for a file under app/static/; unknown paths fail loudly."""
    version = VERSIONS.get(path)
    if version is None:
        raise KeyError(f"no file {path!r} in {STATIC_DIR}")
    return f"{STATIC_PREFIX}{path}?v={version}"


def cache_control(path: str, query_string: bytes) -> str:
    requested = parse_qs(query_string.decode("latin-1")).get("v", [None])[0]
    current = VERSIONS.get(path)
    return CACHE_IMMUTABLE if current is not None and requested == current else CACHE_NO_STORE


class VersionedStaticFiles(StaticFiles):
    """StaticFiles that sets Cache-Control from the requested ?v= (see the module docstring)."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            relative = path.replace(os.sep, "/")
            response.headers["Cache-Control"] = cache_control(relative, scope.get("query_string", b""))
        return response
