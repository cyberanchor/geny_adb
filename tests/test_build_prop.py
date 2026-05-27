"""Tests for the build.prop patcher and parser."""

from __future__ import annotations

from geny_adb.commands.build_prop import _parse_prop, _patch_text

SAMPLE = """\
# Header comment
ro.build.id=SP1A.OLD
ro.build.user=builder

# Another comment
ro.product.model=SM-G960F
"""


def test_parse_prop_basic() -> None:
    parsed = _parse_prop(SAMPLE)
    assert parsed == {
        "ro.build.id": "SP1A.OLD",
        "ro.build.user": "builder",
        "ro.product.model": "SM-G960F",
    }


def test_patch_preserves_comments_and_order() -> None:
    new_text, changes = _patch_text(
        SAMPLE,
        {"ro.build.id": "SP1A.NEW", "ro.product.model": "SM-G960F"},
    )
    assert "ro.build.id" in changes
    assert "ro.product.model" not in changes
    # Comment is still there
    assert "# Header comment" in new_text
    # Replacement happened
    assert "ro.build.id=SP1A.NEW" in new_text
    # Order is preserved (id before user before model)
    assert new_text.index("ro.build.id") < new_text.index("ro.build.user") < new_text.index("ro.product.model")


def test_patch_appends_new_keys_in_block() -> None:
    new_text, changes = _patch_text(SAMPLE, {"ro.brand.new": "value"})
    assert changes["ro.brand.new"] is None
    assert "ro.brand.new=value" in new_text
    assert "added by geny-adb" in new_text


def test_patch_drop_comments_when_requested() -> None:
    new_text, _ = _patch_text(SAMPLE, {}, preserve_comments=False)
    assert "# Header comment" not in new_text
    assert "# Another comment" not in new_text


def test_patch_no_changes_returns_same_keys() -> None:
    new_text, changes = _patch_text(SAMPLE, {"ro.build.id": "SP1A.OLD"})
    assert changes == {}
    # Original lines still present
    assert "ro.build.id=SP1A.OLD" in new_text
