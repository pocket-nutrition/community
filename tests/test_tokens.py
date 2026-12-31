"""The site's own stylesheets read the roles of vendor/tokens.css and nothing else.

A colour, a shadow or a font is written once, in tokens.css (pocket-nutrition-design): changing it there
reaches every page. A literal colour or a palette name here would stay behind.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
TOKENS = STATIC / "vendor" / "tokens.css"
# The site's own stylesheets and the copies of the design system. The shared bars and footer
# (vendor/site-nav.css, vendor/site-footer.css) are checked where they are written, in the website.
CHECKED = ("community.css", "toggletip.css", "vendor/blocks.css", "vendor/pocket-nutrition.css")

_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_DECLARATION = re.compile(r"(?<![\w-])(--[a-zA-Z0-9_-]+)\s*:")
_VAR_USE = re.compile(r"var\(\s*(--[a-zA-Z0-9_-]+)\s*(,)?")
_COLOUR = re.compile(r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})(?![\w-])|(?<![\w-])(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(")


def _css(path: Path) -> str:
    return _COMMENT.sub("", path.read_text(encoding="utf-8"))


def _tokens() -> tuple[set[str], set[str]]:
    """The names tokens.css declares, as (palette, roles): the roles come after the "2. Roles" marker."""
    palette_css, marker, roles_css = TOKENS.read_text(encoding="utf-8").partition("2. Roles */")
    assert marker, "tokens.css has no '2. Roles' section"
    roles = set(_DECLARATION.findall(_COMMENT.sub("", roles_css)))
    return set(_DECLARATION.findall(_COMMENT.sub("", palette_css))) - roles, roles


def test_tokens_file_has_a_palette_and_roles():
    palette, roles = _tokens()
    assert {"--leaf-deep", "--mist"} <= palette
    assert {"--page", "--ground", "--card", "--text", "--action", "--relief"} <= roles


@pytest.mark.parametrize("name", CHECKED)
def test_stylesheet_writes_no_colour(name):
    found = _COLOUR.findall(_css(STATIC / name))
    assert not found, f"{name} writes a colour itself ({found[0]}): use a role of tokens.css"


@pytest.mark.parametrize("name", CHECKED)
def test_stylesheet_reads_roles_only(name):
    palette, roles = _tokens()
    local = set().union(*(set(_DECLARATION.findall(_css(STATIC / other))) for other in CHECKED))
    for variable, fallback in _VAR_USE.findall(_css(STATIC / name)):
        assert variable not in palette, f"{name} reads the palette name {variable}: read a role instead"
        # A name the page may set (a hook) is read with a fallback; anything else must be a role.
        assert variable in roles or variable in local or fallback, f"{name} reads {variable}, which tokens.css does not define"
