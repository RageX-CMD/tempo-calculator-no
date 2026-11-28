"""Atomic settings writes and broken-file recovery."""

from __future__ import annotations

import json

import power_pack_optimizer as opt


def test_atomic_write_json_replaces_target(tmp_path):
    target = tmp_path / "settings.json"
    opt._atomic_write_json(target, {"ok": True})
    assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True}
    assert not target.with_suffix(".json.tmp").exists()


def test_load_user_settings_keeps_bak_on_corrupt_file(tmp_path, monkeypatch):
    settings_path = tmp_path / "user_settings.json"
    settings_path.write_text("{not-json", encoding="utf-8")
    monkeypatch.setattr(opt.paths, "USER_SETTINGS_PATH", settings_path)
    data = opt._load_user_settings()
    assert data["active_profile"] == "Default"
    bak = settings_path.with_suffix(".json.bak")
    assert bak.exists()
    assert bak.read_text(encoding="utf-8") == "{not-json"


def test_save_user_settings_atomic(tmp_path, monkeypatch):
    settings_path = tmp_path / "user_settings.json"
    monkeypatch.setattr(opt.paths, "USER_SETTINGS_PATH", settings_path)
    payload = {
        "active_profile": "Default",
        "profiles": {"Default": {"levels": {"amulette": 1}, "pack_inventory": {}, "item_inventory": {}, "region": "eu"}},
    }
    opt._save_user_settings(payload)
    loaded = json.loads(settings_path.read_text(encoding="utf-8"))
    assert loaded["profiles"]["Default"]["levels"]["amulette"] == 1
