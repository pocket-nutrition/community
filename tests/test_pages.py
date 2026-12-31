"""The redesigned pages: error pages, pagination, source badges, French formatting."""
from __future__ import annotations

from unittest.mock import patch

from app import redis_store

_APPLE = {
    "id": "apple", "names": {"en": {"name": "apple"}, "fr": {"name": "pomme"}}, "food_group": "fruit",
    "states": {"raw": {"portion_g": 167, "density_g_ml": 1.05}},
}


def test_unknown_ingredient_renders_the_styled_404(client):
    r = client.get("/ui/ingredients/chicken_brest")
    assert r.status_code == 404
    assert 'class="pn-error"' in r.text
    assert "<code>chicken_brest</code>" in r.text
    assert 'name="q" value="chicken brest"' in r.text       # the search is prefilled
    assert 'class="group-bar"' in r.text and 'class="site-footer"' in r.text


def test_unknown_url_renders_the_styled_404(client):
    r = client.get("/nope")
    assert r.status_code == 404
    assert 'class="pn-error"' in r.text
    assert "This page is not in the dataset" in r.text


def test_api_and_htmx_errors_stay_json(client):
    r = client.get("/api/ingredients/nonexistent")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    r = client.post("/ui/ingredients/nope/feedback", data={"category": "other", "code": "free", "comment": "x"})
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")


def test_404_page_in_french(client):
    client.cookies.set("lang", "fr")
    html = client.get("/ui/ingredients/nope").text
    assert "Cet ingrédient n’est pas dans le jeu de données" in html


def test_pagination_links_keep_the_filters(client, fake_redis):
    for i in range(60):
        redis_store.set_ingredient(f"food_{i:02d}", {"id": f"food_{i:02d}", "names": {"en": {"name": f"food {i:02d}"}},
                                                     "food_group": "fruit", "states": {"raw": {}}})
    html = client.get("/ui/ingredients?group=fruit&sort=name").text
    assert '<nav class="pagination"' in html
    assert 'href="/ui/ingredients?q=&amp;group=fruit&amp;sort=name&amp;page=2" rel="next"' in html
    assert 'aria-current="page"><span class="visually-hidden">Page 1</span>' in html
    page2 = client.get("/ui/ingredients/search?group=fruit&sort=name&page=2").text
    assert "51–60 of 60" in page2
    assert 'rel="prev"' in page2


def test_empty_search_shows_the_empty_state(client, fake_redis):
    redis_store.set_ingredient("apple", _APPLE)
    html = client.get("/ui/ingredients/search?q=kohlrabi").text
    assert 'class="empty-state"' in html
    assert "No ingredient matches “kohlrabi”" in html


def test_every_source_has_a_badge(client, fake_redis):
    redis_store.set_ingredient("apple", _APPLE)
    for source, sid in (("usda_foundation", "1750340"), ("usda_sr", "171688"), ("ciqual", "13039")):
        redis_store.set_mapping({"source": source, "source_id": sid, "label": "Apples, raw",
                                 "canonical_ingredient_id": "apple", "confidence": 1.0})
    html = client.get("/ui/ingredients/apple").text
    assert 'class="pn-badge badge-source-usda_foundation">USDA Foundation<' in html
    assert 'class="pn-badge badge-source-usda_sr">USDA SR Legacy<' in html
    stats = client.get("/ui/stats").text
    assert 'badge-source-usda_foundation">USDA Foundation<' in stats


def test_contribute_opens_the_food_dataset_guide(client):
    html = client.get("/ui/ingredients").text
    nav = html.split('aria-label="Food Dataset">')[1].split("</nav>")[0]
    assert 'href="https://pocketnutrition.org/docs/contribute/food-dataset"' in nav
    footer = html.split('<footer class="site-footer">')[1]
    assert 'href="https://pocketnutrition.org/docs/contribute/knowledge-editor">Knowledge Editor' in footer


def test_ingredient_page_in_french_uses_french_number_formatting(client, fake_redis):
    client.cookies.set("lang", "fr")
    redis_store.set_ingredient("apple", _APPLE)
    redis_store.set_relationship("apple", "boiled", {
        "raw_id": "apple", "cooking_method": "boiled", "yield_factor": 0.916, "confidence": 0.85,
    })
    pairs = [{"cooking_method": "boiled", "source": "ciqual", "is_theoretical": False, "yield_f": 0.916,
              "cooked": {"energy_kcal": 150.5, "protein_g": 0.3, "fat_g": None, "carbohydrates_g": 12.66, "water_g": 80.0}}]
    with patch("app.db.get_ingredient_training_pairs", return_value=pairs):
        html = client.get("/ui/ingredients/apple").text
    assert "1,05 g/mL" in html                    # density
    assert "0,916" in html                        # yield factor
    assert "150,5" in html and "12,7" in html     # cooked values
    assert 'title="Confiance : 85 %"' in html
    assert "Profil : " in html
    assert "1.05" not in html and "0.916" not in html


def test_ingredient_page_in_english_keeps_decimal_points(client, fake_redis):
    redis_store.set_ingredient("apple", _APPLE)
    html = client.get("/ui/ingredients/apple").text
    assert "1.05 g/mL" in html
    assert "Profile: " in html


def test_french_strings_use_typographic_apostrophes_and_no_break_spaces():
    import re
    from app.i18n import TRANSLATIONS
    def values(d):
        for v in d.values():
            yield from (values(v) if isinstance(v, dict) else [v])
    for text in values(TRANSLATIONS["fr"]):
        visible = re.sub(r"<[^>]*>", "", text)
        assert "'" not in visible, text
        assert not re.search(r" [:;?!]", visible), text
        assert not re.search(r"\d%", visible), text


def test_ingredient_page_shows_the_model_yield_when_knowledge_has_none(client, fake_redis):
    # The relationship only holds retentions, the weight change is the model's.
    redis_store.set_ingredient("apple", _APPLE)
    redis_store.set_relationship("apple", "boiled", {
        "raw_id": "apple", "cooking_method": "boiled", "confidence": 0.85,
        "nutrient_retention": {"vitamin_c_mg": 0.6},
    })
    pairs = [{"cooking_method": "boiled", "source": "studied", "is_theoretical": False, "yield_f": 0.916, "cooked": {}}]
    with patch("app.db.get_ingredient_training_pairs", return_value=pairs):
        page = client.get("/ui/ingredients/apple")

    assert page.status_code == 200
    assert "0.916" in page.text
    assert "85%" not in page.text  # that confidence is not about the model's yield


def test_ingredient_page_without_any_yield(client, fake_redis):
    redis_store.set_ingredient("apple", _APPLE)
    redis_store.set_relationship("apple", "boiled", {"raw_id": "apple", "cooking_method": "boiled"})
    with patch("app.db.get_ingredient_training_pairs", return_value=[]):
        assert client.get("/ui/ingredients/apple").status_code == 200
    assert client.get("/api/relationships").json()[0]["yield_factor"] is None
