"""Guided feedback catalog for the "report an issue" flow on the ingredient page.

Mirrors pocket-nutrition-api's FeedbackController allowlist and the sandbox/iOS/Android
FeedbackCatalog: five categories of common mistakes, each listing specific errors, each
with the input its value needs. Category/error codes MUST stay in sync with the api
allowlist (FeedbackController.CODES_BY_CATEGORY) or submissions are rejected with 400.

Labels are transcribed from the copy deck of pocket-nutrition-contracts, which the apps
follow: `label` and `placeholder` from strings/fr.json, `label_en` and `placeholder_en`
from strings/en.json, under feedback.category, .error, .placeholder and .option.
tests/test_feedback_catalog.py compares them with the deck when a sibling contracts
checkout is present. The French here keeps straight apostrophes and ordinary spaces. The
surrounding chrome (buttons, modal copy) is translated via app.i18n.
"""
from __future__ import annotations

from pydantic import BaseModel


class FeedbackOption(BaseModel):
    code: str
    label: str
    label_en: str


class FeedbackErrorDef(BaseModel):
    code: str
    label: str
    label_en: str
    input_kind: str  # "number" | "number_unit" | "select" | "text"
    suffix: str | None = None
    units: list[str] = []
    options: list[FeedbackOption] = []
    placeholder: str | None = None
    placeholder_en: str | None = None
    # What current on-page value to show next to the field, if any. The first five
    # codes below mirror the shared deck's CurrentValueHint; name_fr/name_en/food_group
    # are this client's own addition (unambiguous single values on this page, unlike
    # iOS/Android's nutrient hints which don't apply here — see ingredient_detail.html).
    hint: str | None = None


class FeedbackCategory(BaseModel):
    code: str
    label: str
    label_en: str
    errors: list[FeedbackErrorDef]


SERVING_UNITS = [
    FeedbackOption(code="pinch", label="pincée", label_en="pinch"),
    FeedbackOption(code="teaspoon", label="cuillère à café", label_en="teaspoon"),
    FeedbackOption(code="tablespoon", label="cuillère à soupe", label_en="tablespoon"),
    FeedbackOption(code="cup", label="tasse", label_en="cup"),
    FeedbackOption(code="handful", label="poignée", label_en="handful"),
    FeedbackOption(code="small_handful", label="petite poignée", label_en="small handful"),
    FeedbackOption(code="glass", label="verre", label_en="glass"),
]

FOOD_GROUPS = [
    FeedbackOption(code="meat", label="viande", label_en="meat"),
    FeedbackOption(code="fish", label="poisson", label_en="fish"),
    FeedbackOption(code="shellfish", label="fruits de mer", label_en="shellfish"),
    FeedbackOption(code="vegetable", label="légume", label_en="vegetable"),
    FeedbackOption(code="cereal", label="céréale", label_en="cereal"),
    FeedbackOption(code="dairy", label="produit laitier", label_en="dairy"),
    FeedbackOption(code="beverage", label="boisson", label_en="drink"),
    FeedbackOption(code="egg", label="œuf", label_en="egg"),
    FeedbackOption(code="fat", label="matière grasse", label_en="fat"),
    FeedbackOption(code="fruit", label="fruit", label_en="fruit"),
    FeedbackOption(code="legume", label="légumineuse", label_en="legume"),
    FeedbackOption(code="nut_seed", label="fruit à coque / graine", label_en="nut / seed"),
    FeedbackOption(code="spice_herb", label="épice / herbe", label_en="spice / herb"),
    FeedbackOption(code="sweetener", label="édulcorant", label_en="sweetener"),
    FeedbackOption(code="baked_good", label="produit de boulangerie", label_en="baked good"),
    FeedbackOption(code="sauce", label="sauce", label_en="sauce"),
    FeedbackOption(code="processed_meat", label="charcuterie", label_en="cured meat"),
    FeedbackOption(code="prepared_dish", label="plat préparé", label_en="prepared dish"),
    FeedbackOption(code="seaweed", label="algue", label_en="seaweed"),
    FeedbackOption(code="alcohol", label="alcool", label_en="alcohol"),
    FeedbackOption(code="other", label="autre", label_en="other"),
]

COOKING_METHODS = [
    FeedbackOption(code="raw", label="cru", label_en="raw"),
    FeedbackOption(code="boiled", label="bouilli", label_en="boiled"),
    FeedbackOption(code="steamed", label="vapeur", label_en="steamed"),
    FeedbackOption(code="grilled", label="grillé", label_en="grilled"),
    FeedbackOption(code="roasted", label="rôti", label_en="roasted"),
    FeedbackOption(code="fried", label="frit", label_en="fried"),
    FeedbackOption(code="cooked", label="cuit (générique)", label_en="cooked (generic)"),
]

DISPLAY_UNITS = [
    FeedbackOption(code="g", label="grammes (g)", label_en="grams (g)"),
    FeedbackOption(code="ml", label="millilitres (ml)", label_en="millilitres (ml)"),
]

SERVING_MODES = [
    FeedbackOption(code="item", label="à l'unité", label_en="by the piece"),
    FeedbackOption(code="weight", label="au poids", label_en="by weight"),
    FeedbackOption(code="volume", label="au volume", label_en="by volume"),
    FeedbackOption(code="measure", label="à la mesure", label_en="by the measure"),
]

RAW_COOKED = [
    FeedbackOption(code="raw", label="cru", label_en="raw"),
    FeedbackOption(code="cooked", label="cuit", label_en="cooked"),
    FeedbackOption(code="both", label="les deux", label_en="both"),
]

CATEGORIES: list[FeedbackCategory] = [
    FeedbackCategory(
        code="nutrition",
        label="Valeurs nutritionnelles",
        label_en="Nutrition values",
        errors=[
            FeedbackErrorDef(code="energy", label="Énergie", label_en="Energy", input_kind="number", suffix="kcal"),
            FeedbackErrorDef(code="protein", label="Protéines", label_en="Protein", input_kind="number", suffix="g"),
            FeedbackErrorDef(code="fat", label="Lipides", label_en="Fat", input_kind="number", suffix="g"),
            FeedbackErrorDef(code="carbs", label="Glucides", label_en="Carbohydrates", input_kind="number", suffix="g"),
            FeedbackErrorDef(code="fiber", label="Fibres", label_en="Fibre", input_kind="number", suffix="g"),
            FeedbackErrorDef(
                code="other_nutrient", label="Autre nutriment", label_en="Other nutrient", input_kind="text",
                placeholder="ex : vitamine C ~ 12 mg", placeholder_en="e.g. vitamin C ~ 12 mg",
            ),
        ],
    ),
    FeedbackCategory(
        code="identity",
        label="Identité",
        label_en="Identity",
        errors=[
            FeedbackErrorDef(
                code="name_fr", label="Nom (français)", label_en="Name (French)", input_kind="text",
                placeholder="nom correct en français", placeholder_en="correct French name",
                hint="name_fr",
            ),
            FeedbackErrorDef(
                code="name_en", label="Nom (anglais)", label_en="Name (English)", input_kind="text",
                placeholder="correct English name", placeholder_en="correct English name",
                hint="name_en",
            ),
            FeedbackErrorDef(
                code="food_group", label="Groupe alimentaire", label_en="Food group", input_kind="select",
                options=FOOD_GROUPS, hint="food_group",
            ),
            FeedbackErrorDef(
                code="aliases", label="Noms alternatifs / synonymes", label_en="Other names / synonyms",
                input_kind="text",
                placeholder="ex : poivre, poivre moulu", placeholder_en="e.g. pepper, ground pepper",
            ),
            FeedbackErrorDef(
                code="wrong_ingredient", label="Mauvais ingrédient reconnu", label_en="Wrong food recognised",
                input_kind="text",
                placeholder="le bon ingrédient serait…", placeholder_en="the right food would be…",
            ),
        ],
    ),
    FeedbackCategory(
        code="measures",
        label="Mesures & portions",
        label_en="Measures & portions",
        errors=[
            FeedbackErrorDef(
                code="reference_weight", label="Poids de référence", label_en="Reference weight",
                input_kind="number_unit", units=["g", "ml"], hint="reference_weight",
            ),
            FeedbackErrorDef(
                code="serving_unit", label="Unité de mesure manquante (ex : pincée)",
                label_en="Missing measure (e.g. pinch)", input_kind="select",
                options=SERVING_UNITS, hint="serving_units",
            ),
            FeedbackErrorDef(
                code="display_unit", label="Unité d'affichage", label_en="Display unit", input_kind="select",
                options=DISPLAY_UNITS, hint="display_unit",
            ),
            FeedbackErrorDef(
                code="serving_mode", label="Mode de portion", label_en="Portion mode", input_kind="select",
                options=SERVING_MODES,
            ),
            FeedbackErrorDef(code="density", label="Densité", label_en="Density", input_kind="number", suffix="g/ml"),
        ],
    ),
    FeedbackCategory(
        code="cooking",
        label="Cuisson",
        label_en="Cooking",
        errors=[
            FeedbackErrorDef(
                code="yield", label="Rendement après cuisson", label_en="Weight after cooking", input_kind="number",
                suffix="%",
            ),
            FeedbackErrorDef(
                code="cooking_method", label="Méthode de cuisson manquante", label_en="Missing cooking method",
                input_kind="select", options=COOKING_METHODS, hint="cooking_method",
            ),
            FeedbackErrorDef(
                code="raw_cooked", label="Se mange cru / cuit", label_en="Eaten raw / cooked", input_kind="select",
                options=RAW_COOKED, hint="raw_cooked",
            ),
        ],
    ),
    FeedbackCategory(
        code="other",
        label="Autre / nouvelle information",
        label_en="Other / new information",
        errors=[
            FeedbackErrorDef(
                code="free", label="Autre remarque", label_en="Other remark", input_kind="text",
                placeholder="décrivez le problème ou la nouvelle information",
                placeholder_en="describe the problem or the new information",
            ),
        ],
    ),
]

CODES_BY_CATEGORY: dict[str, set[str]] = {cat.code: {e.code for e in cat.errors} for cat in CATEGORIES}


def _option_en(option: FeedbackOption) -> FeedbackOption:
    return option.model_copy(update={"label": option.label_en})


def _error_en(error: FeedbackErrorDef) -> FeedbackErrorDef:
    return error.model_copy(update={
        "label": error.label_en,
        "placeholder": error.placeholder_en,
        "options": [_option_en(o) for o in error.options],
    })


CATEGORIES_EN: list[FeedbackCategory] = [
    cat.model_copy(update={"label": cat.label_en, "errors": [_error_en(e) for e in cat.errors]})
    for cat in CATEGORIES
]


def categories_for(lang: str) -> list[FeedbackCategory]:
    """The catalog with `label` and `placeholder` in `lang` ("en" or "fr"). Codes never change."""
    return CATEGORIES_EN if lang == "en" else CATEGORIES


def error_label(category: str, code: str, lang: str) -> str:
    """"Category › error" for a stored correction; its bare code when the catalog no longer has it."""
    for cat in categories_for(lang):
        for err in cat.errors:
            if (cat.code, err.code) == (category, code):
                return f"{cat.label} › {err.label}"
    return code
