"""The report dialog's catalog in each language, and the "?" help toggletips."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app import feedback_catalog, redis_store
from app.static_assets import static_url

_DECK = Path(__file__).resolve().parents[2] / "pocket-nutrition-contracts" / "strings" / "fr.json"

_APPLE = {
    "id": "apple", "name_en": "apple", "name_fr": "pomme", "food_group": "fruit",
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


@pytest.mark.skipif(not _DECK.exists(), reason="no sibling pocket-nutrition-contracts checkout")
def test_catalog_matches_the_contracts_deck():
    deck = json.loads(_DECK.read_text())["feedback"]["catalog"]
    lists = deck["optionLists"]

    def deck_options(name):
        return [(o["code"], o["fr"], o["en"]) for o in lists[name]["options"]] if name else []

    expected = [
        (c["code"], c["fr"], c["en"], [
            (e["code"], e["fr"], e["en"], e.get("placeholder"), e.get("placeholderEn"), deck_options(e.get("options")))
            for e in c["errors"]
        ])
        for c in deck["categories"]
    ]
    actual = [
        (c.code, c.label, c.label_en, [
            (e.code, e.label, e.label_en, e.placeholder, e.placeholder_en,
             [(o.code, o.label, o.label_en) for o in e.options])
            for e in c.errors
        ])
        for c in feedback_catalog.CATEGORIES
    ]
    assert actual == expected


def test_english_page_shows_the_english_catalog(client, fake_redis):
    redis_store.set_ingredient("apple", _APPLE)
    html = client.get("/ui/ingredients/apple").text
    assert ">Nutrition values</button>" in html
    assert ">Measures &amp; portions</button>" in html
    assert ">Wrong food recognised</button>" in html
    assert 'placeholder="e.g. vitamin C ~ 12 mg"' in html
    assert '<option value="teaspoon">teaspoon</option>' in html
    assert "Valeurs nutritionnelles" not in html
    assert "cuillère à café" not in html


def test_french_page_keeps_the_french_catalog(client, fake_redis):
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
