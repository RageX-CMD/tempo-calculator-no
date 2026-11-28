"""Cancel during state x target loop (P3#12)."""

from __future__ import annotations

from threading import Event


import power_pack_optimizer as opt


def test_cancel_event_abort_mid_search(eu_optimizer):
    _systems, packs, zero, make_input = eu_optimizer
    packs_big = {**{k: 0 for k in packs}, "Kampfkraft Paket": 5, "Kampfkraft Paket 2": 5}
    inp = make_input(pack_inventory=packs_big, pack_options=packs, levels=zero)
    cancel = Event()
    cancel.set()
    allocation, gain, summaries, _inv, meta = opt.optimize_pack_allocation(
        optimizer_input=inp,
        cancel_event=cancel,
    )
    assert meta.optimality_label == "cancelled"
    assert allocation == {}
    assert gain == 0.0
    assert summaries == {}
