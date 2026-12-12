"""The shared stylesheets are copies (scripts/sync_design.py): never edited here."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from app.static_assets import static_url

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "app" / "static" / "vendor"
MANIFEST = json.loads((VENDOR / "SOURCES.json").read_text())


@pytest.mark.parametrize("name", sorted(MANIFEST))
def test_vendored_file_matches_its_recorded_hash(name):
    data = (VENDOR / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == MANIFEST[name]["sha256"], (
        f"{name} was edited by hand: change it in {MANIFEST[name]['repository']} and run scripts/sync_design.py"
    )


@pytest.mark.parametrize("name", sorted(MANIFEST))
def test_vendored_file_is_the_recorded_commit(name):
    entry = MANIFEST[name]
    repo = ROOT.parent / entry["repository"]
    if not (repo / ".git").exists():
        pytest.skip(f"no sibling clone of {entry['repository']}")
    shown = subprocess.run(["git", "-C", str(repo), "show", f"{entry['commit']}:{entry['path']}"], capture_output=True)
    if shown.returncode != 0:
        pytest.skip(f"{entry['repository']} clone does not have {entry['commit'][:7]} yet")
    assert shown.stdout == (VENDOR / name).read_bytes()


def test_every_page_loads_the_shared_stylesheets(client):
    html = client.get("/ui/about").text
    for name in ("pocket-nutrition.css", "site-nav.css", "site-footer.css"):
        assert f'href="{static_url(f"vendor/{name}")}"' in html
    assert f'href="{static_url("community.css")}"' in html
    assert "<style>" not in html
