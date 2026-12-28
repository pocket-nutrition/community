"""The report dialog's catalog in each language, and the "?" help toggletips."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app import feedback_catalog, redis_store
from app.static_assets import static_url

_DECK = Path(__file__).resolve().parents[2] / "pocket-nutrition-contracts" / "strings"

_APPLE = {
    "id": "apple", "names": {"en": {"name": "apple"}, "fr": {"name": "pomme"}}, "food_group": "fruit",
    "serving_mode": "measure",
    "states": {"raw": {"portion_g": 167, "density_g_ml": 1.05}},
}


def test_every_entry_has_english():
    for cat in feedback_catalog.CATEGORIES:
        assert cat.label_en
        for err in cat.errors:
            assert err.label_en
            assert (err.placeholder is None) == (err.placeholder_en is None), err.code
            assert all(o.label_en for o in err.options), err.code


def test_english_catalog_keeps_the_codes():
    def codes(cats):
        return [(c.code, [(e.code, [o.code for o in e.options]) for e in c.errors]) for c in cats]

    assert codes(feedback_catalog.categories_for("en")) == codes(feedback_catalog.CATEGORIES)
    assert feedback_catalog.categories_for("fr") is feedback_catalog.CATEGORIES


def _deck_key(*parts: str) -> str:
    """The deck's key for these codes: `serving_unit`, `small_handful` -> `servingUnit.smallHandful`."""
    return ".".join(re.sub(r"_(\w)", lambda m: m[1].upper(), part) for part in parts)


def _plain_typography(text: str) -> str:
    """The deck sets ’ and no-break spaces, which this catalog leaves out."""
    return text.replace("\u2019", "'").replace("\u00a0", " ")


@pytest.mark.skipif(not (_DECK / "en.json").exists(), reason="no sibling pocket-nutrition-contracts checkout")
@pytest.mark.parametrize("lang, label, placeholder", [
    ("fr", "label", "placeholder"),
    ("en", "label_en", "placeholder_en"),
])
def test_catalog_matches_the_contracts_deck(lang, label, placeholder):
    deck = {
        key.removeprefix("feedback."): _plain_typography(text)
        for key, text in json.loads((_DECK / f"{lang}.json").read_text(encoding="utf-8")).items()
        if re.match(r"feedback\.(category|error|placeholder|option)\.", key)
    }
    catalog = {}
    for category in feedback_catalog.CATEGORIES:
        catalog[_deck_key("category", category.code)] = getattr(category, label)
        for error in category.errors:
            catalog[_deck_key("error", error.code)] = getattr(error, label)
            if error.placeholder:
                catalog[_deck_key("placeholder", error.code)] = getattr(error, placeholder)
            for option in error.options:
                catalog[_deck_key("option", error.code, option.code)] = getattr(option, label)
    assert {key: _plain_typography(text) for key, text in catalog.items()} == deck


def test_english_page_shows_the_english_catalog(client, signed_in, fake_redis):
    redis_store.set_ingredient("apple", _APPLE)
    html = client.get("/ui/ingredients/apple").text
    assert ">Nutrition values</button>" in html
    assert ">Measures &amp; portions</button>" in html
    assert ">Wrong food recognised</button>" in html
    assert 'placeholder="e.g. vitamin C ~ 12 mg"' in html
    assert '<option value="teaspoon">teaspoon</option>' in html
    assert "Valeurs nutritionnelles" not in html
    assert "cuillère à café" not in html


def test_french_page_keeps_the_french_catalog(client, signed_in, fake_redis):
    redis_store.set_ingredient("apple", _APPLE)
    client.cookies.set("lang", "fr")
    html = client.get("/ui/ingredients/apple").text
    assert ">Valeurs nutritionnelles</button>" in html
    assert '<option value="teaspoon">cuillère à café</option>' in html
    assert "Nutrition values" not in html


@pytest.mark.parametrize("lang, name, text", [
    ("en", "Explain", "A 0-100 score blending three things"),
    ("fr", "Expliquer", "Un score sur 100 combinant trois choses"),
])
def test_help_buttons_are_toggletips(client, fake_redis, lang, name, text):
    redis_store.set_ingredient("apple", _APPLE)
    client.cookies.set("lang", lang)
    html = client.get("/ui/ingredients/apple").text
    buttons = re.findall(r"<button[^>]*data-toggletip[^>]*>", html)
    assert len(buttons) >= 3       # data confidence, sources, serving mode (no table without data)
    for button in buttons:
        assert 'aria-expanded="false"' in button
        assert f'aria-label="{name}"' in button
        assert "title=" not in button
        tip_id = re.search(r'aria-controls="([^"]+)"', button).group(1)
        assert f'aria-describedby="{tip_id}"' in button
        assert re.search(rf'<span class="toggletip-bubble" id="{tip_id}" role="tooltip" hidden>[^<]+</span>', html)
    assert text in html
    assert f'<link rel="stylesheet" href="{static_url("toggletip.css")}">' in html
