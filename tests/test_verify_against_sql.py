"""The raw-SQL verifier must accept real optimizer output and reject tampered results (O5)."""

from __future__ import annotations

from dataclasses import replace

import pytest

import power_pack_optimizer as opt
from tests.test_golden import _levels_for
from tests.verify_against_sql import verify_against_raw_sql


@pytest.fixture(scope="module")
def midgame_result(loaded_eu):
    systems, packs, level_config, ta_costs = loaded_eu
    inv = {ptype: 0 for ptype in packs}
    inv["Kampfkraft Paket"] = 400
    inv["Kampfkraft Paket 2"] = 100
    inp = opt.OptimizerInput(
        systems=tuple(systems),
        current_levels=_levels_for("mid", systems),
        roster={},
        pack_inventory=inv,
        pack_options=packs,
        item_inventory={"training_potion": 50},
        teamarbeit_costs=dict(ta_costs),
        teamarbeit_level_config=dict(level_config),
    )
    alloc, tempo, summaries, inv_used, _meta = opt.optimize_pack_allocation(optimizer_input=inp)
    return inp, alloc, tempo, summaries, inv_used


def _check(db_path, result):
    inp, alloc, tempo, summaries, inv_used = result
    verify_against_raw_sql(
        db_path, inp, allocation=alloc, total_tempo=tempo, summaries=summaries, inventory_used=inv_used
    )


def test_real_midgame_result_passes(db_path, midgame_result):
    _check(db_path, midgame_result)


def test_rejects_inflated_level_gain(db_path, midgame_result):
    inp, alloc, tempo, summaries, inv_used = midgame_result
    key = next(k for k in summaries if k.startswith("veredelung_"))
    bad = dict(summaries)
    bad[key] = replace(summaries[key], speed_gained=summaries[key].speed_gained + 5)
    with pytest.raises(AssertionError, match=key):
        _check(db_path, (inp, alloc, tempo + 5, bad, inv_used))


def test_rejects_underpaid_level_cost(db_path, midgame_result):
    inp, alloc, tempo, summaries, inv_used = midgame_result
    key = next(k for k, s in summaries.items() if k != "amulette" and s.items_used)
    item = next(iter(summaries[key].items_used))
    bad = dict(summaries)
    used = dict(summaries[key].items_used)
    used[item] -= 1
    bad[key] = replace(summaries[key], items_used=used)
    with pytest.raises(AssertionError, match="not a sum of SQL cost rows"):
        _check(db_path, (inp, alloc, tempo, bad, inv_used))


def test_rejects_missing_pack(db_path, midgame_result):
    inp, alloc, tempo, summaries, inv_used = midgame_result
    key = max(alloc, key=lambda k: alloc[k])
    bad = dict(alloc)
    bad[key] -= alloc[key]
    with pytest.raises(AssertionError, match="supply"):
        _check(db_path, (inp, bad, tempo, summaries, inv_used))


def test_rejects_level_beyond_sql_max(db_path, midgame_result):
    inp, alloc, tempo, summaries, inv_used = midgame_result
    key = next(k for k in summaries if k.startswith("myoboku_"))
    bad = dict(summaries)
    bad[key] = replace(summaries[key], end_level=999)
    with pytest.raises(AssertionError, match="level range"):
        _check(db_path, (inp, alloc, tempo, bad, inv_used))
