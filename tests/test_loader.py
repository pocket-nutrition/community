"""Knowledge reload into Redis (fake Gitea, fake Redis)."""

from app import loader, redis_store
from app.github_client import github


def _reload_with(monkeypatch, files: dict[str, str]) -> None:
    monkeypatch.setattr(github, "iter_yaml_files", lambda branch: iter(files.items()))
    loader.reload()


def test_mapping_without_cooking_method_keeps_it_absent(monkeypatch):
    # FNDDS rows without a method are "as eaten", not raw; ingest needs the absence.
    _reload_with(monkeypatch, {
        "source_mappings/usda/2708361.yaml":
            "source: usda\nsource_id: '2708361'\ncanonical_ingredient_id: barley\nlabel: Barley\n",
    })

    assert redis_store.get_mapping("usda", "2708361")["cooking_method"] is None


def test_mapping_cooking_method_is_kept(monkeypatch):
    _reload_with(monkeypatch, {
        "source_mappings/bls/C141000.yaml":
            "source: bls\nsource_id: C141000\ncanonical_ingredient_id: barley\ncooking_method: raw\n",
    })

    assert redis_store.get_mapping("bls", "C141000")["cooking_method"] == "raw"


def test_mapping_ignored_reason_is_kept(monkeypatch):
    _reload_with(monkeypatch, {
        "source_mappings/bls/T204152.yaml":
            "source: bls\nsource_id: T204152\ncanonical_ingredient_id: cod\ncooking_method: steamed\n"
            "ignored: weight gain no measured yield supports\n",
    })

    mapping = redis_store.get_mapping("bls", "T204152")
    assert mapping["ignored"] == "weight gain no measured yield supports"
    assert mapping["canonical_ingredient_id"] == "cod"


# ---------------------------------------------------------------------------
# One yield per (ingredient, method): the mean of its studies
# ---------------------------------------------------------------------------

def _study(source: str, yield_factor: float, **extra) -> dict:
    return {"raw_id": "potato", "cooking_method": "roasted", "source": source,
            "yield_factor": yield_factor, "confidence": 0.8, **extra}


def test_a_single_study_is_returned_as_it_is():
    entry = _study("bls_pair", 1.03)

    assert loader._aggregate_relationships([entry]) == entry


def test_measured_studies_are_averaged():
    result = loader._aggregate_relationships([_study("fsanz_npc", 0.76), _study("usda_ah102", 0.80)])

    assert result["yield_factor"] == 0.78
    assert result["study_count"] == 2


def test_a_deduced_yield_does_not_count_when_a_measurement_exists():
    # Potato roasted: 1.03 deduced from the energy of two table rows, 0.76 weighed.
    result = loader._aggregate_relationships([_study("bls_pair", 1.03), _study("fsanz_npc", 0.76)])

    assert result["yield_factor"] == 0.76
    assert result["source"] == "fsanz_npc"


def test_deduced_yields_are_averaged_when_nothing_was_measured():
    result = loader._aggregate_relationships([_study("bls_pair", 0.60), _study("mccance_pair", 0.70)])

    assert result["yield_factor"] == 0.65


def test_several_files_of_one_source_count_as_one_study():
    # USDA publishes one yield per sub-cut: four files must not outweigh another study.
    usda = [_study("usda_yield_mp_r2", y) for y in (0.70, 0.72, 0.74, 0.76)]

    result = loader._aggregate_relationships([*usda, _study("fsanz_npc", 0.67)])

    assert result["yield_factor"] == 0.7
    assert result["study_count"] == 2


def test_an_ignored_study_is_left_out():
    result = loader._aggregate_relationships([
        _study("bls_pair", 0.54),
        _study("livsmedelsverket_yield", 0.73, ignored="fried with added fat"),
    ])

    assert result["yield_factor"] == 0.54
    assert "ignored" not in result


def test_a_pair_whose_studies_are_all_ignored_has_no_relationship():
    assert loader._aggregate_relationships([_study("livsmedelsverket_yield", 0.73, ignored="fat")]) is None


def test_retention_comes_from_a_study_that_has_one():
    result = loader._aggregate_relationships([
        _study("fsanz_npc", 0.76),
        _study("bls_pair", 1.03, nutrient_retention={"vitamin_c_mg": 0.65}),
    ])

    assert result["yield_factor"] == 0.76
    assert result["nutrient_retention"] == {"vitamin_c_mg": 0.65}


def test_a_file_without_a_yield_only_brings_its_retention():
    # *_pair files keep their retentions, the cooking model computes the weight.
    retention_only = {"raw_id": "potato", "cooking_method": "roasted", "source": "bls_pair", "confidence": 0.9,
                      "nutrient_retention": {"vitamin_c_mg": 0.65}}

    result = loader._aggregate_relationships([retention_only, _study("fsanz_npc", 0.76)])

    assert (result["yield_factor"], result["source"], result["study_count"]) == (0.76, "fsanz_npc", 1)
    assert result["nutrient_retention"] == {"vitamin_c_mg": 0.65}


def test_files_without_any_yield_make_a_relationship_without_yield():
    retention_only = {"raw_id": "potato", "cooking_method": "roasted", "source": "bls_pair", "confidence": 0.8,
                      "nutrient_retention": {"vitamin_c_mg": 0.65}}

    result = loader._aggregate_relationships([retention_only, {**retention_only, "source": "ciqual_pair"}])

    assert "yield_factor" not in result
    assert result["nutrient_retention"] == {"vitamin_c_mg": 0.65}
