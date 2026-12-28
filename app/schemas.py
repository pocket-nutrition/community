from __future__ import annotations

from typing import Optional
from pydantic import BaseModel


class ServingUnit(BaseModel):
    unit: str
    label_fr: str
    label_en: Optional[str] = None
    volume_ml: float
    grams: float


UNIT_LABELS_FR: dict[str, str] = {
    "pinch":         "pincée",
    "teaspoon":      "c.à.c.",
    "tablespoon":    "c.à.s.",
    "cup":           "tasse",
    "handful":       "poignée",
    "small_handful": "petite poignée",
    "leaf_handful":  "poignée de feuilles",
    "glass":         "verre",
    "shot":          "dose",
    "bowl":          "bol",
    "scoop":         "mesurette",
}


class StateMetadata(BaseModel):
    portion_g: Optional[float] = None
    density_g_ml: Optional[float] = None


class FoodNames(BaseModel):
    """What a food is called in one language."""
    name: str
    plural: Optional[str] = None
    aliases: list[str] = []
    unit_label: Optional[str] = None


class Ingredient(BaseModel):
    id: str
    # Two-letter language code → names. Knowledge guarantees "en".
    names: dict[str, FoodNames]
    food_group: str
    states: dict[str, StateMetadata]
    notes: Optional[str] = None
    can_eat_raw: Optional[bool] = None
    can_eat_cooked: Optional[bool] = None
    typical_state: Optional[str] = None
    serving_unit_types: list[str] = []
    serving_units: list[ServingUnit] = []
    display_unit: Optional[str] = None
    absorption_factors: dict[str, float] = {}
    serving_mode: Optional[str] = None

    def name(self, lang: str) -> str:
        """The name in this language, else the English one."""
        return self.names[lang if lang in self.names else "en"].name

    def other_name(self, lang: str) -> Optional[str]:
        """The name in the other language of the site, shown under the main one."""
        other = "en" if lang == "fr" else "fr"
        return self.names[other].name if {"fr", other} <= self.names.keys() else None

    def all_aliases(self, lang: str) -> list[str]:
        """The aliases of every language, those of `lang` first."""
        by_preference = sorted(self.names, key=lambda code: code != lang)
        return [alias for code in by_preference for alias in self.names[code].aliases]

    def unit_label(self, lang: str) -> Optional[str]:
        """The name of one unit in this language, else in the first language that has one."""
        by_preference = sorted(self.names, key=lambda code: code != lang)
        return next((label for code in by_preference if (label := self.names[code].unit_label)), None)


class SourceMapping(BaseModel):
    source: str
    source_id: str
    canonical_ingredient_id: Optional[str] = None
    label: Optional[str] = None
    match_method: Optional[str] = None
    confidence: Optional[float] = None
    notes: Optional[str] = None
    # Preparation state of the source row. Absent / "raw" = raw reference;
    # any other value groups the row under that cooking method on the UI.
    cooking_method: Optional[str] = None


class CookingRelationship(BaseModel):
    raw_id: str
    cooking_method: str
    # Absent when nobody measured it: the cooking model then computes it.
    yield_factor: Optional[float] = None
    confidence: Optional[float] = None
    source: Optional[str] = None
    notes: Optional[str] = None
    nutrient_retention: dict[str, float] = {}
