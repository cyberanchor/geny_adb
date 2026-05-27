"""Smoke-tests for the CLI wiring (uses click's CliRunner)."""

from __future__ import annotations

from click.testing import CliRunner

from geny_adb.cli import main


def test_help_renders() -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "Unified ADB toolkit" in result.output
    for cmd in ("info", "disable", "enable", "cleanup", "apk", "prop", "devices"):
        assert cmd in result.output


def test_subcommand_help_renders() -> None:
    runner = CliRunner()
    for subcommand in (
        ["info", "--help"],
        ["disable", "--help"],
        ["enable", "--help"],
        ["cleanup", "--help"],
        ["apk", "install", "--help"],
        ["prop", "apply", "--help"],
        ["prop", "dump", "--help"],
        ["prop", "diff", "--help"],
        ["devices", "--help"],
    ):
        result = runner.invoke(main, subcommand)
        assert result.exit_code == 0, f"{subcommand} help failed: {result.output}"


def test_version_flag() -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "geny-adb" in result.output


def test_info_list_sections() -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["info", "--list-sections"])
    assert result.exit_code == 0
    assert "overview" in result.output
    assert "identifiers" in result.output
    assert "all_props" in result.output
