"""The shared stylesheets are copies (scripts/sync_design.py): never edited here."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from app.static_assets import static_url

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "app" / "static" / "vendor"
MANIFEST = json.loads((VENDOR / "SOURCES.json").read_text())
# In the order the pages link them: values, shared blocks, components, then the shared bars and footer.
LOAD_ORDER = ("tokens.css", "blocks.css", "pocket-nutrition.css", "site-nav.css", "site-footer.css")


def _sync_script():
    spec = importlib.util.spec_from_file_location("sync_design", ROOT / "scripts" / "sync_design.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_shared_stylesheet_is_a_recorded_copy():
    assert sorted(MANIFEST) == sorted(LOAD_ORDER) == sorted(_sync_script().FILES)
    assert sorted(p.name for p in VENDOR.glob("*.css")) == sorted(LOAD_ORDER)


@pytest.mark.parametrize("name", sorted(MANIFEST))
def test_vendored_file_matches_its_recorded_hash(name):
    data = (VENDOR / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == MANIFEST[name]["sha256"], (
        f"{name} was edited by hand: change it in {MANIFEST[name]['repository']} and run scripts/sync_design.py"
    )


@pytest.mark.parametrize("name", sorted(MANIFEST))
def test_vendored_file_is_the_recorded_commit(name):
    entry = MANIFEST[name]
    repo = _sync_script().source_repo(entry["repository"])
    if not (repo / ".git").exists():
        pytest.skip(f"no clone of {entry['repository']}")
    shown = subprocess.run(["git", "-C", str(repo), "show", f"{entry['commit']}:{entry['path']}"], capture_output=True)
    if shown.returncode != 0:
        pytest.skip(f"{entry['repository']} clone does not have {entry['commit'][:7]} yet")
    assert shown.stdout == (VENDOR / name).read_bytes()


def test_every_page_loads_the_shared_stylesheets(client):
    html = client.get("/ui/about").text
    links = [f'href="{static_url(f"vendor/{name}")}"' for name in LOAD_ORDER] + [f'href="{static_url("community.css")}"']
    positions = [html.find(link) for link in links]
    assert -1 not in positions, "a shared stylesheet is not linked"
    assert positions == sorted(positions), "tokens come first, then blocks, components, bars, and the site's own styles"
    assert "<style>" not in html


def test_a_clone_elsewhere_is_named_by_its_environment_variable(monkeypatch, tmp_path):
    sync = _sync_script()
    monkeypatch.delenv("PN_DESIGN_DIR", raising=False)
    monkeypatch.delenv("PN_WEBSITE_DIR", raising=False)
    assert sync.source_repo("pocket-nutrition-design") == ROOT.parent / "pocket-nutrition-design"
    monkeypatch.setenv("PN_DESIGN_DIR", str(tmp_path))
    assert sync.source_repo("pocket-nutrition-design") == tmp_path.resolve()
    assert sync.source_repo("pocket-nutrition-website") == ROOT.parent / "pocket-nutrition-website"
    monkeypatch.setenv("PN_WEBSITE_DIR", str(tmp_path))
    assert sync.source_repo("pocket-nutrition-website") == tmp_path.resolve()
