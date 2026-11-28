from __future__ import annotations

from tempo_calc.regions import _region_db_path, _region_has_data


def test_eu_region_has_dump():
    assert _region_db_path("eu") is not None
    assert _region_has_data("eu")


def test_na_asia_have_no_dump_yet():
    assert _region_db_path("na") is None
    assert _region_db_path("asia") is None
    assert not _region_has_data("na")
    assert not _region_has_data("asia")
