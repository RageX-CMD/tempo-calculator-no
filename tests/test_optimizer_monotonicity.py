"""Monotonicity regressions: more resources must not reduce tempo (review P1#6)."""

from __future__ import annotations

from tempo_calc.models import PackOption
from tempo_calc.optimizer import optimize_pack_allocation


def test_more_packs_same_type_never_lowers_tempo(eu_optimizer):
    _systems, packs, zero, make_input = eu_optimizer
    levels = dict(zero)
    inv = {"Kampfkraft Paket": 40, "Kampfkraft Paket 2": 20}
    for ptype in packs:
        inv.setdefault(ptype, 0)
    base_inp = make_input(pack_inventory=inv, pack_options=packs, levels=levels)
    _alloc, tempo_base, *_ = optimize_pack_allocation(optimizer_input=base_inp)
    more_inv = dict(inv)
    more_inv["Kampfkraft Paket"] = 80
    more_inp = make_input(pack_inventory=more_inv, pack_options=packs, levels=levels)
    _, tempo_more, *_ = optimize_pack_allocation(optimizer_input=more_inp)
    assert tempo_more >= tempo_base - 1e-6


def test_third_pack_type_with_stock_never_lowers_tempo(eu_optimizer):
    _systems, packs, zero, make_input = eu_optimizer
    levels = dict(zero)
    pack_opts = {
        **packs,
        "Custom Pack A": [
            PackOption("Custom Pack A", "Training Potion x25", "training_potion", 25),
            PackOption("Custom Pack A", "Cave Key x20", "cave_key", 20),
        ],
    }
    base_inv = {"Kampfkraft Paket": 100, "Kampfkraft Paket 2": 50, "Custom Pack A": 0}
    for ptype in pack_opts:
        base_inv.setdefault(ptype, 0)
    base_inp = make_input(pack_inventory=base_inv, pack_options=pack_opts, levels=levels)
    _, tempo_two_pack, *_ = optimize_pack_allocation(optimizer_input=base_inp)

    with_third = dict(base_inv)
    with_third["Custom Pack A"] = 80
    third_inp = make_input(pack_inventory=with_third, pack_options=pack_opts, levels=levels)
    _, tempo_third, *_ = optimize_pack_allocation(optimizer_input=third_inp)
    assert tempo_third >= tempo_two_pack - 1e-6


def test_loose_items_never_lowers_tempo(eu_optimizer):
    _systems, packs, zero, make_input = eu_optimizer
    levels = dict(zero)
    inv = {"Kampfkraft Paket": 30, "Kampfkraft Paket 2": 10}
    for ptype in packs:
        inv.setdefault(ptype, 0)
    base_inp = make_input(pack_inventory=inv, pack_options=packs, levels=levels, item_inventory={})
    _, tempo_base, *_ = optimize_pack_allocation(optimizer_input=base_inp)
    items = {"training_potion": 200, "cave_key": 80, "amulet_stone": 10}
    item_inp = make_input(
        pack_inventory=inv,
        pack_options=packs,
        levels=levels,
        item_inventory=items,
    )
    _, tempo_items, *_ = optimize_pack_allocation(optimizer_input=item_inp)
    assert tempo_items >= tempo_base - 1e-6
