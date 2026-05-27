"""Tests for the F-Droid v2 index parser."""

from __future__ import annotations

import json
from pathlib import Path

from geny_adb.commands.apk_install import _parse_index


def _write_index(tmp_path: Path, payload: dict) -> Path:
    p = tmp_path / "index-v2.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


def test_parse_index_picks_highest_version_code(tmp_path: Path) -> None:
    payload = {
        "packages": {
            "org.fossify.clock": {
                "metadata": {},
                "versions": {
                    "hash1": {
                        "file": {"name": "/org.fossify.clock_5.apk", "sha256": "aaa", "size": 100},
                        "manifest": {"versionName": "1.0", "versionCode": 5},
                    },
                    "hash2": {
                        "file": {"name": "/org.fossify.clock_10.apk", "sha256": "bbb", "size": 200},
                        "manifest": {"versionName": "1.5", "versionCode": 10},
                    },
                },
            },
            "com.example.other": {
                "versions": {
                    "h": {
                        "file": {"name": "/other.apk", "sha256": "ccc", "size": 1},
                        "manifest": {"versionName": "2.0", "versionCode": 2},
                    }
                }
            },
        }
    }
    p = _write_index(tmp_path, payload)

    result = _parse_index(p, {"org.fossify.clock", "missing.pkg"})
    assert set(result.keys()) == {"org.fossify.clock"}
    pkg = result["org.fossify.clock"]
    assert pkg.version_code == 10
    assert pkg.version_name == "1.5"
    assert pkg.apk_name == "/org.fossify.clock_10.apk"
    assert pkg.sha256 == "bbb"
    assert pkg.size == 200
    assert pkg.local_filename == "org.fossify.clock_10.apk"


def test_parse_index_skips_versions_missing_required_fields(tmp_path: Path) -> None:
    payload = {
        "packages": {
            "p1": {
                "versions": {
                    "h1": {"file": {"name": "/p1.apk", "size": 1}, "manifest": {"versionCode": 1}},  # missing sha256
                    "h2": {
                        "file": {"name": "/p1.apk", "sha256": "deadbeef", "size": 1},
                        "manifest": {"versionCode": 2, "versionName": "0.2"},
                    },
                }
            }
        }
    }
    p = _write_index(tmp_path, payload)
    result = _parse_index(p, {"p1"})
    assert result["p1"].version_code == 2
