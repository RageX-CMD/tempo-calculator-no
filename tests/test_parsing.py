"""Parsing and settings-migration helpers."""

from __future__ import annotations

import json

import pytest

import power_pack_optimizer as opt


def test_parse_named_count_equals_and_colon():
    assert opt._parse_named_count("Kampfkraft Paket=12") == ("Kampfkraft Paket", 12)
    assert opt._parse_named_count("Training Potion:3") == ("Training Potion", 3)


def test_parse_named_count_rejects_bad_input():
    with pytest.raises(ValueError):
        opt._parse_named_count("no-separator")
    with pytest.raises(ValueError):
        opt._parse_named_count("x=-1")
    with pytest.raises(ValueError):
        opt._parse_named_count("=5")


def test_parse_define_pack_spec():
    name, options = opt._parse_define_pack_spec(
        "Custom Pack|training_potion:25|cave_key:20|Secret Scroll Fragments:15"
    )
    assert name == "Custom Pack"
    assert len(options) == 3
    assert options[0].item_type == "training_potion"
    assert options[0].item_count == 25
    assert options[1].item_type == "cave_key"
    assert options[2].item_type == "secret_scroll_fragment"


def test_parse_teamarbeit_roster_modern_and_legacy():
    nodes = opt._teamarbeit_level_nodes(opt.EU_TEAMARBEIT_LEVEL_CONFIG)
    roster = opt._parse_teamarbeit_roster("1:0:2, 3:5:1", level_nodes=nodes)
    assert roster[(1, 0)] == 2
    assert roster[(3, 5)] == 1

    legacy = opt._parse_teamarbeit_roster("2:3", level_nodes=nodes)
    # legacy completed_level:count -> start of next incomplete level
    assert sum(legacy.values()) == 3
    assert all(isinstance(pos, tuple) and len(pos) == 2 for pos in legacy)


def test_parse_teamarbeit_roster_rejects_bad():
    nodes = opt._teamarbeit_level_nodes(opt.EU_TEAMARBEIT_LEVEL_CONFIG)
    with pytest.raises(ValueError):
        opt._parse_teamarbeit_roster("not-a-roster", level_nodes=nodes)
    with pytest.raises(ValueError):
        opt._parse_teamarbeit_roster("1:2:3:4", level_nodes=nodes)


def test_migrate_schriftstein_levels():
    migrated = opt._migrate_schriftstein_levels({"schriftsteine": 7, "amulette": 2})
    assert migrated["amulette"] == 2
    assert "schriftsteine" not in migrated
    for i in range(1, 6):
        assert migrated[f"schriftstein_{i}"] == 7


def test_load_user_settings_migrates_flat_format(tmp_path, monkeypatch):
    settings_path = tmp_path / "user_settings.json"
    settings_path.write_text(
        json.dumps(
            {
                "levels": {"schriftsteine": 4, "amulette": 1},
                "pack_inventory": {"Kampfkraft Paket": 10},
                "item_inventory": {"cave_key": 5},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(opt.paths, "USER_SETTINGS_PATH", settings_path)
    data = opt._load_user_settings()
    assert "profiles" in data
    profile = data["profiles"]["Default"]
    assert profile["levels"]["schriftstein_1"] == 4
    assert profile["levels"]["amulette"] == 1
    assert profile["pack_inventory"]["Kampfkraft Paket"] == 10
    assert profile["item_inventory"]["cave_key"] == 5
