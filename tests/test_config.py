"""Tests for the YAML config loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from geny_adb.core.config import (
    load_packaged_yaml,
    load_yaml,
    resolve_preset,
    resolve_profile,
)
from geny_adb.core.exceptions import ConfigError


def test_load_yaml_round_trip(tmp_path: Path) -> None:
    p = tmp_path / "ok.yaml"
    p.write_text("key: value\nlist:\n  - one\n  - two\n", encoding="utf-8")
    data = load_yaml(p)
    assert data == {"key": "value", "list": ["one", "two"]}


def test_load_yaml_missing(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_yaml(tmp_path / "absent.yaml")


def test_load_yaml_invalid(tmp_path: Path) -> None:
    p = tmp_path / "bad.yaml"
    p.write_text(": not a mapping :\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_yaml(p)


def test_load_yaml_non_mapping_root(tmp_path: Path) -> None:
    p = tmp_path / "list.yaml"
    p.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_yaml(p)


def test_packaged_profile_loads() -> None:
    data = load_packaged_yaml("geny_adb.profiles", "samsung_s10.yaml")
    assert data["name"].startswith("Samsung")
    assert "common" in data
    assert "paths" in data


def test_resolve_profile_builtin() -> None:
    data = resolve_profile("samsung_s10")
    assert data["common"]["ro.product.model"] == "SM-G973F"


def test_all_builtin_profiles_load() -> None:
    for name, expected_model in [
        ("samsung_s10", "SM-G973F"),
        ("pixel_8", "Pixel 8"),
        ("oneplus_11", "CPH2451"),
        ("xiaomi_13", "2211133G"),
    ]:
        data = resolve_profile(name)
        assert data["common"]["ro.product.model"] == expected_model
        assert isinstance(data.get("paths"), list) and data["paths"]
        assert "ro.build.fingerprint" in data["common"]


def test_resolve_preset_builtin() -> None:
    data = resolve_preset("default", kind="disable")
    assert "packages" in data
    assert any(p.startswith("com.android.") for p in data["packages"])


def test_resolve_profile_path(tmp_path: Path) -> None:
    p = tmp_path / "custom.yaml"
    p.write_text("name: x\ncommon: {ro.x: y}\n", encoding="utf-8")
    data = resolve_profile(p)
    assert data == {"name": "x", "common": {"ro.x": "y"}}
