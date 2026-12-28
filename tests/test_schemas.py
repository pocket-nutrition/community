from __future__ import annotations

from app.schemas import Ingredient

_YOGURT = Ingredient(
    id="yogurt", food_group="dairy", states={"raw": {}},
    names={
        "en": {"name": "yogurt", "aliases": ["yoghurt"], "unit_label": "pot"},
        "fr": {"name": "yaourt", "aliases": ["yogourt"], "unit_label": "pot de yaourt"},
        "de": {"name": "Joghurt"},
    },
)


def test_a_food_is_shown_in_the_language_of_the_page():
    assert _YOGURT.name("fr") == "yaourt"
    assert _YOGURT.name("de") == "Joghurt"


def test_a_language_without_a_name_falls_back_to_english():
    assert _YOGURT.name("es") == "yogurt"


def test_the_second_name_is_the_other_language_of_the_site():
    assert _YOGURT.other_name("fr") == "yogurt"
    assert _YOGURT.other_name("en") == "yaourt"


def test_a_food_without_a_french_name_has_no_second_name():
    fig = Ingredient(id="fig", names={"en": {"name": "fig"}}, food_group="fruit", states={"raw": {}})
    assert fig.other_name("en") is None
    assert fig.other_name("fr") is None


def test_aliases_start_with_the_language_of_the_page():
    assert _YOGURT.all_aliases("fr") == ["yogourt", "yoghurt"]
    assert _YOGURT.all_aliases("en") == ["yoghurt", "yogourt"]


def test_unit_label_falls_back_to_a_language_that_has_one():
    assert _YOGURT.unit_label("fr") == "pot de yaourt"
    assert _YOGURT.unit_label("de") == "pot"
