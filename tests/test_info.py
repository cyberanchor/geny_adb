"""Smoke tests for the info command renderers."""

from __future__ import annotations

from geny_adb.commands.info import _render_html, _render_json, _render_text

SAMPLE = {
    "device": "emulator-5554",
    "generated_at": "2026-05-22T12:27:00+00:00",
    "sections": {
        "overview": {"Model": "SM-G973F", "Brand": "samsung"},
        "identifiers": {"Android ID": "abc123", "IMEI": "N/A"},
        "packages": ["com.android.phone", "com.android.settings"],
        "storage": "Filesystem ...\n/dev/block/dm-0 ...",
    },
}


def test_text_renderer_includes_all_sections() -> None:
    text = _render_text(SAMPLE)
    assert "OVERVIEW" in text
    assert "IDENTIFIERS" in text
    assert "PACKAGES" in text
    assert "STORAGE" in text
    assert "com.android.phone" in text
    assert "/dev/block/dm-0" in text


def test_json_renderer_round_trips() -> None:
    import json
    out = _render_json(SAMPLE)
    parsed = json.loads(out)
    assert parsed["device"] == "emulator-5554"
    assert parsed["sections"]["overview"]["Model"] == "SM-G973F"


def test_html_renderer_emits_expected_structure() -> None:
    html = _render_html(SAMPLE)
    assert "<table>" in html
    assert "ul class=\"list\"" in html
    assert "<pre>" in html
    assert "SM-G973F" in html
    assert "emulator-5554" in html
