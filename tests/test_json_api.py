"""Launcher JSON interface (--describe / --json-in)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tempo_calc.json_api import describe, run_request
from tests.verify_solution import verify_solution

REPO = Path(__file__).resolve().parents[1]


def test_describe_lists_systems_items_and_packs():
    data = describe()
    keys = {s["key"] for s in data["systems"]}
    assert {"amulette", "schriftstein_1", "veredelung_helm", "myoboku_tai"} <= keys
    assert "schriftsteine" not in keys
    items = {i["key"]: i for i in data["items"]}
    assert "cave_key" in items and "Cave Key" in items["cave_key"]["aliases"]
    assert {p["name"] for p in data["packs"]} >= {"Kampfkraft Paket", "Kampfkraft Paket 2"}


def test_run_request_matches_direct_optimizer_and_reports_unknowns():
    res = run_request(
        {
            "schema": 1,
            "levels": {"amulette": 3, "unknown_system": 4},
            "packs": {"Kampfkraft Paket": 60, "Kampfkraft Paket 2": 40, "Nope Pack": 5},
            "items": {"Cave Key": 80, "Trainingstrank": 10, "???": 1},
            "beam": 200,
        }
    )
    assert res["ok"] is True
    assert res["tempo"] > 0
    assert res["packs_used"] <= 100
    assert sum(a["count"] for a in res["allocation"]) == res["packs_used"]
    assert any("unknown_system" in w for w in res["warnings"])
    assert any("Nope Pack" in w for w in res["warnings"])
    assert any("???" in w for w in res["warnings"])
    assert res["inventory_used"].get("cave_key", 0) <= 80
    assert abs(sum(s["gain"] for s in res["systems"]) - res["tempo"]) < 1e-6


def test_run_request_result_is_consistent(loaded_eu):
    """The JSON path builds the same OptimizerInput the verifier understands."""
    from tempo_calc import json_api

    warnings: list[str] = []
    request = {"packs": {"Kampfkraft Paket": 50}, "items": {"cave_key": 40}, "beam": 100}
    inp = json_api._build_input(request, warnings)
    from tempo_calc.optimizer import optimize_pack_allocation

    alloc, tempo, summaries, inv_used, _meta = optimize_pack_allocation(optimizer_input=inp)
    verify_solution(inp, allocation=alloc, total_tempo=tempo, summaries=summaries, inventory_used=inv_used)
    assert run_request(request)["tempo"] == tempo


def test_bad_schema_and_level_clamping():
    assert run_request({"schema": 99})["ok"] is False
    res = run_request({"levels": {"amulette": 999}, "packs": {"Kampfkraft Paket": 1}, "beam": 50})
    assert res["ok"] is True
    assert any("clamped" in w for w in res["warnings"])


def test_cli_json_roundtrip_keeps_stdout_clean(tmp_path):
    req = tmp_path / "req.json"
    req.write_text(json.dumps({"packs": {"Kampfkraft Paket": 20}, "beam": 50}), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "power_pack_optimizer.py", "--json-in", str(req)],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True and payload["tempo"] > 0

    out = tmp_path / "describe.json"
    proc = subprocess.run(
        [sys.executable, "power_pack_optimizer.py", "--describe", "--json-out", str(out)],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["schema"] == 1


def test_amulet_bonus_is_attributed_when_amulet_keeps_its_level(loaded_eu):
    """Regression: stone upgrades raise the bonus of an unchanged amulet; that tempo had no summary."""
    from tempo_calc import json_api
    from tempo_calc.optimizer import optimize_pack_allocation

    inp = json_api._build_input(
        {"levels": {"amulette": 3}, "packs": {"Kampfkraft Paket": 60, "Kampfkraft Paket 2": 40}, "beam": 200}, []
    )
    alloc, tempo, summaries, inv_used, _meta = optimize_pack_allocation(optimizer_input=inp)
    assert abs(sum(s.speed_gained for s in summaries.values()) - tempo) < 1e-6
    verify_solution(inp, allocation=alloc, total_tempo=tempo, summaries=summaries, inventory_used=inv_used)
