"""Clone pocket-nutrition-knowledge from GitHub and populate Redis.

Called at service startup and by POST /admin/reload.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

import yaml

from app.github_client import github
from app import redis_store

log = logging.getLogger(__name__)


def _parse_yaml(content: str) -> dict | None:
    try:
        return yaml.safe_load(content)
    except yaml.YAMLError as exc:
        log.warning("YAML parse error: %s", exc)
        return None


# Sources whose yield is a weight change someone measured: used alone when there is one.
# The *_pair files hold no yield, only nutrient retentions: the cooking model of
# ingest computes the weight change from the table rows.
_MEASURED_YIELD_SOURCES = frozenset({
    "fsanz_npc", "usda_ah102", "usda_yield", "usda_yield_mp_r2", "livsmedelsverket_yield",
})


def _aggregate_relationships(entries: list[dict]) -> dict | None:
    """Merge the studies of one (raw_id, method) into one Redis entry, or None without any.

    Each YAML file is one study of the pair. No source is the reference: the yield is the mean
    of the studies, where
    - a file with `ignored` (a reason, e.g. cooked with added fat) is left out;
    - several files of one source (USDA sub-cuts) are one study, their mean;
    - a file without `yield_factor` only brings its retention;
    - measured studies are used alone when there is one, the others otherwise.
    Without any yield the entry has no `yield_factor`. The other fields come from the most confident study used; the retention from the most
    confident file that has one. A single file is returned unchanged.
    """
    kept = [e for e in entries if not e.get("ignored")]
    if not kept:
        return None
    if len(kept) == 1:
        return kept[0]

    by_source: dict[str, list[dict]] = {}
    for entry in kept:
        if entry.get("yield_factor") is not None:
            by_source.setdefault(entry.get("source") or "", []).append(entry)
    measured = {s: es for s, es in by_source.items() if s in _MEASURED_YIELD_SOURCES}
    used = measured or by_source

    study_yields = [sum(e["yield_factor"] for e in es) / len(es) for es in used.values()]
    used_entries = [e for es in used.values() for e in es] or kept

    def confidence(entry: dict) -> float:
        return entry.get("confidence") or 0.0

    base = max(used_entries, key=confidence)
    with_retention = [e for e in sorted(kept, key=confidence, reverse=True) if e.get("nutrient_retention")]
    return {
        **base,
        **({"nutrient_retention": with_retention[0]["nutrient_retention"]} if with_retention else {}),
        **({"yield_factor": round(sum(study_yields) / len(study_yields), 4)} if study_yields else {}),
        "confidence": confidence(base),
        "study_count": len(used),
        "variant_count": len(used_entries),
    }


def reload() -> dict[str, int]:
    log.info("Reloading knowledge cache from GitHub (archive download)")

    counts = {"ingredients": 0, "mappings": 0, "unlinked_mappings": 0, "relationships": 0, "recipes": 0, "errors": 0, "unit_types": 0}

    redis_store.flush()

    # Relationships are staged and aggregated before writing so that multiple
    # variant files for the same (raw_id, method) are merged into one Redis key.
    rel_staging: dict[tuple[str, str], list[dict]] = {}

    for path, content in github.iter_yaml_files("main"):
        data = _parse_yaml(content)
        if data is None:
            counts["errors"] += 1
            continue

        if path == "serving_unit_types.yaml":
            redis_store.set_unit_types(data)
            counts["unit_types"] += 1

        elif path.startswith("ingredients/"):
            slug = data.get("id")
            if slug:
                redis_store.set_ingredient(slug, data)
                counts["ingredients"] += 1

        elif path.startswith("source_mappings/"):
            src = data.get("source")
            src_id = data.get("source_id")
            if src and src_id:
                redis_store.set_mapping({
                    "source": src,
                    "source_id": str(src_id),
                    "canonical_ingredient_id": data.get("canonical_ingredient_id"),
                    "label": data.get("label"),
                    "match_method": data.get("match_method"),
                    "confidence": data.get("confidence"),
                    "notes": data.get("notes"),
                    # Kept as written: an absent method means "raw" for Ciqual or BLS but "as
                    # eaten" for FNDDS, and ingest tells them apart.
                    "cooking_method": data.get("cooking_method"),
                    # A reason not to use the row although it describes the ingredient: ingest
                    # leaves it out, this site still shows it.
                    "ignored": data.get("ignored"),
                })
                counts["mappings"] += 1
                if not data.get("canonical_ingredient_id"):
                    counts["unlinked_mappings"] += 1

        elif path.startswith("recipes/"):
            recipe_id = data.get("id")
            if recipe_id:
                redis_store.set_recipe(recipe_id, data)
                counts["recipes"] += 1

        elif path.startswith("cooking_relationships/"):
            raw_id = data.get("raw_id")
            method = data.get("cooking_method")
            if raw_id and method:
                rel_staging.setdefault((raw_id, method), []).append(data)

    for (raw_id, method), entries in rel_staging.items():
        aggregated = _aggregate_relationships(entries)
        if aggregated is None:
            continue
        redis_store.set_relationship(raw_id, method, aggregated)
        counts["relationships"] += 1

    redis_store.set_loaded_at(datetime.now(UTC).isoformat())
    log.info("Cache reload complete: %s", counts)
    return counts
