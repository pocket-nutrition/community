from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

from app import redis_store
from app.i18n import SUPPORTED, TRANSLATIONS, format_number, resolve_lang

_TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"
_NESTED = ("groups", "methods", "states", "serving_modes", "raw_nutrients")


def _request(cookie: str | None = None, accept: str | None = None):
    class _Req:
        cookies = {"lang": cookie} if cookie else {}
        headers = {"accept-language": accept} if accept else {}
    return _Req()


def test_cookie_sets_the_language():
    assert resolve_lang(_request(cookie="fr", accept="en-US,en")) == "fr"
    assert resolve_lang(_request(cookie="en", accept="fr-FR")) == "en"


def test_invalid_cookie_falls_back_to_english():
    assert resolve_lang(_request(cookie="de", accept="fr-FR,fr;q=0.9")) == "en"


def test_browser_language_is_ignored():
    assert resolve_lang(_request(accept="fr-FR,fr;q=0.9,en;q=0.8")) == "en"
    assert resolve_lang(_request(accept="de-DE,de;q=0.9")) == "en"


def test_default_is_english():
    assert resolve_lang(_request()) == "en"


def test_translation_key_parity():
    assert set(TRANSLATIONS) == set(SUPPORTED)
    en, fr = TRANSLATIONS["en"], TRANSLATIONS["fr"]
    assert set(en.keys()) == set(fr.keys())
    for nested in _NESTED:
        assert set(en[nested].keys()) == set(fr[nested].keys())


def test_every_key_has_a_value_in_both_languages():
    for lang in SUPPORTED:
        for key, value in TRANSLATIONS[lang].items():
            if key in _NESTED:
                assert all(v.strip() for v in value.values()), (lang, key)
            else:
                assert value.strip(), (lang, key)


def test_format_number_uses_the_language_decimal_separator():
    assert format_number(1.5, "%.2f", "en") == "1.50"
    assert format_number(1.5, "%.2f", "fr") == "1,50"
    assert format_number(-1.25, "%+.1f", "fr") == "-1,2"
    assert format_number(210.5, "%+.1f", "en") == "+210.5"


def _visible_template_text(source: str) -> str:
    """Template text a visitor reads that does not come from a Jinja expression."""
    source = re.sub(r"<(style|script)\b.*?</\1>", " ", source, flags=re.S)
    source = re.sub(r"\{#.*?#\}|\{%.*?%\}|\{\{.*?\}\}", " ", source, flags=re.S)
    source = re.sub(r"<!--.*?-->|<[^>]+>", " ", source, flags=re.S)
    return source


def test_stats_template_has_no_hard_coded_words():
    text = _visible_template_text((_TEMPLATES / "stats.html").read_text())
    brand = {"Food", "Dataset", "Pocket", "Nutrition"}
    assert set(re.findall(r"[A-Za-z]{2,}", text)) <= brand


def test_raw_source_section_has_no_hard_coded_words_besides_source_names():
    source = (_TEMPLATES / "ingredient_detail.html").read_text()
    section = source[source.index("{% set total_refs"):source.index("{% set all_mappings = [] %}")]
    proper_names = {"Ciqual", "McCance", "Widdowson", "USDA", "Foundation", "SR", "Legacy", "FNDDS",
                    "Cooking", "Yields", "FDC", "amp"}
    words = set(re.findall(r"[A-Za-z]{2,}", _visible_template_text(section)))
    assert words <= proper_names, words - proper_names


def test_stats_page_in_french(client):
    client.cookies.set("lang", "fr")
    html = client.get("/ui/stats").text
    assert "<title>Statistiques — Food Dataset · Pocket Nutrition</title>" in html
    assert '<h1 class="page-title">Statistiques</h1>' in html
    assert "Base de connaissances" in html
    assert "Correspondances sources" in html
    assert "Knowledge base" not in html


def test_stats_page_in_english_is_unchanged(client):
    html = client.get("/ui/stats").text
    assert "<title>Stats — Food Dataset · Pocket Nutrition</title>" in html
    assert '<h1 class="page-title">Stats</h1>' in html
    assert "Knowledge base" in html
    assert "No data — run ingest pipeline first." in html


_EGG = {"id": "egg", "names": {"en": {"name": "Egg"}, "fr": {"name": "Œuf"}}, "food_group": "egg", "states": {"raw": {}}}
_CIQUAL_ROW = {
    **{field: None for field in TRANSLATIONS["en"]["raw_nutrients"]},
    "alim_code": 22000, "alim_nom_fr": "Œuf, cru", "energy_kcal": 140.0, "proteins_g": 12.5,
}
_YIELD_ROW = {"food_description": "Egg, whole", "cooking_description": "Boiled",
              "cooking_yield_pct": 98.4, "moisture_change_pct": -1.5, "fat_change_pct": None}


def _raw_source_section(client, lang: str) -> str:
    client.cookies.set("lang", lang)
    redis_store.set_ingredient("egg", _EGG)
    redis_store.set_mapping({"source": "ciqual", "source_id": "22000", "label": "Œuf, cru",
                             "canonical_ingredient_id": "egg", "confidence": 1.0})
    with patch("app.db.get_ciqual_rows", return_value=[_CIQUAL_ROW]), \
            patch("app.db.get_usda_cooking_yield_rows", return_value=[_YIELD_ROW]):
        html = client.get("/ui/ingredients/egg").text
    title = TRANSLATIONS[lang]["raw_references_title"]
    return html[html.index(title):html.index(TRANSLATIONS[lang]["provenance_desc"])]


def test_raw_source_section_in_french(client, fake_redis):
    section = _raw_source_section(client, "fr")
    for label in ("Pour 100 g de partie comestible", "Macronutriments", "Énergie (kcal)",
                  "Protéines (g)", "Valeur", "Rendement %", "Sélectionnez une référence"):
        assert label in section, label
    assert "140,0" in section and "12,50" in section and "-1,5" in section
    for english in ("Per 100 g", "Macronutrients", "Proteins", "Select a reference", ">raw<"):
        assert english not in section, english


def test_raw_source_section_in_english(client, fake_redis):
    section = _raw_source_section(client, "en")
    for label in ("Per 100 g edible portion", "Macronutrients", "Proteins (g)", "Yield %", ">raw<"):
        assert label in section, label
    assert "140.0" in section and "12.50" in section
