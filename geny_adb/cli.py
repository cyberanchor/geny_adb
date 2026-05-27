"""Top-level CLI for geny-adb.

The CLI exposes one verb per legacy script:

* ``info``    – collect device info, dump as text or HTML.
* ``disable`` – disable system packages via ``pm disable-user``.
* ``enable``  – re-enable previously disabled packages.
* ``cleanup`` – wipe identifiers (android_id, advertising_id, accounts).
* ``apk``     – F-Droid installer (uses the modern ``index-v2.json``).
* ``prop``    – apply / dump / diff fingerprint profiles in ``build.prop``.

Every sub-command inherits the global ``--device``, ``--verbose`` /
``--quiet`` and ``--log-file`` options defined here.
"""

from __future__ import annotations

import sys
from pathlib import Path

import click

from geny_adb import __version__
from geny_adb.commands import apk_install, build_prop, cleanup, disable, info
from geny_adb.core.adb import AdbClient
from geny_adb.core.logging import configure_logging

CONTEXT_SETTINGS = {
    "help_option_names": ["-h", "--help"],
    "max_content_width": 110,
}


@click.group(
    name="geny-adb",
    context_settings=CONTEXT_SETTINGS,
    help=(
        "Unified ADB toolkit for Genymotion emulators.\n\n"
        "Run any sub-command with --help for its flags. Examples:\n\n"
        "  \b\n"
        "  geny-adb info --format html -o report.html\n"
        "  geny-adb disable --preset default\n"
        "  geny-adb cleanup --preset default\n"
        "  geny-adb apk install --preset default\n"
        "  geny-adb prop apply --profile samsung_s10 --reboot\n"
    ),
)
@click.version_option(__version__, "-V", "--version", prog_name="geny-adb")
@click.option(
    "-d", "--device", "device",
    metavar="SERIAL",
    default=None,
    help=(
        "ADB device serial to target. Required when several devices are connected; "
        "use 'all' to target every connected device (commands that support it)."
    ),
)
@click.option(
    "-v", "--verbose", is_flag=True,
    help="Lower the console log level to DEBUG.",
)
@click.option(
    "-q", "--quiet", is_flag=True,
    help="Raise the console log level to WARNING (suppresses INFO).",
)
@click.option(
    "--trace", is_flag=True,
    help="Lower the console log level all the way to TRACE (very chatty).",
)
@click.option(
    "--log-file",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Append TRACE-level logs to this file (regardless of console level).",
)
@click.option(
    "--adb-path",
    metavar="PATH",
    default=None,
    help="Override the 'adb' executable (defaults to the one on $PATH).",
)
@click.pass_context
def main(
    ctx: click.Context,
    device: str | None,
    verbose: bool,
    quiet: bool,
    trace: bool,
    log_file: Path | None,
    adb_path: str | None,
) -> None:
    """Entry-point invoked by the ``geny-adb`` script and ``python -m geny_adb``."""
    logger = configure_logging(verbose=verbose, quiet=quiet, trace=trace, log_file=log_file)
    logger.trace(  # type: ignore[attr-defined]
        "cli.main entered: device=%s verbose=%s quiet=%s trace=%s log_file=%s adb_path=%s",
        device, verbose, quiet, trace, log_file, adb_path,
    )
    ctx.ensure_object(dict)
    ctx.obj["device"] = device
    ctx.obj["adb_path"] = adb_path
    ctx.obj["verbose"] = verbose
    ctx.obj["trace"] = trace
    ctx.obj["log_file"] = log_file


# ---------------------------------------------------------------------------
# devices: utility command (not in original scripts but always handy)
# ---------------------------------------------------------------------------


@main.command(
    "devices",
    context_settings=CONTEXT_SETTINGS,
    help="List ADB devices currently in the 'device' state.",
)
@click.pass_context
def cmd_devices(ctx: click.Context) -> None:
    adb_path = ctx.obj.get("adb_path")
    serials = AdbClient.list_devices(adb_path=adb_path)
    if not serials:
        click.echo("(no devices)")
        sys.exit(1)
    for serial in serials:
        click.echo(serial)


# ---------------------------------------------------------------------------
# info
# ---------------------------------------------------------------------------


@main.command(
    "info",
    context_settings=CONTEXT_SETTINGS,
    help="Collect device information and emit a text or HTML report.",
)
@click.option(
    "-f", "--format", "fmt",
    type=click.Choice(["text", "html", "json"], case_sensitive=False),
    default="text",
    show_default=True,
    help="Report format.",
)
@click.option(
    "-o", "--output",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Write the report to this file instead of stdout.",
)
@click.option(
    "--sections",
    metavar="LIST",
    default=None,
    help=(
        "Comma-separated list of sections to include (default: all). "
        "Use 'geny-adb info --list-sections' to discover available names."
    ),
)
@click.option(
    "--list-sections", is_flag=True,
    help="Print available section names and exit.",
)
@click.pass_context
def cmd_info(
    ctx: click.Context,
    fmt: str,
    output: Path | None,
    sections: str | None,
    list_sections: bool,
) -> None:
    if list_sections:
        for name in info.AVAILABLE_SECTIONS:
            click.echo(name)
        return
    section_list = [s.strip() for s in sections.split(",")] if sections else None
    info.run(
        device=ctx.obj.get("device"),
        adb_path=ctx.obj.get("adb_path"),
        fmt=fmt.lower(),
        output=output,
        sections=section_list,
    )


# ---------------------------------------------------------------------------
# disable / enable
# ---------------------------------------------------------------------------


@main.command(
    "disable",
    context_settings=CONTEXT_SETTINGS,
    help="Disable system packages on the device via 'pm disable-user'.",
)
@click.option(
    "-p", "--preset", default="default", show_default=True,
    help="Built-in preset name (under geny_adb/presets/disable_*.yaml) or path to a YAML file.",
)
@click.option(
    "--package", "extra_packages", multiple=True, metavar="PKG",
    help="Additional package to disable (repeatable). Combined with the preset list.",
)
@click.option(
    "--dry-run", is_flag=True,
    help="Print what would be disabled without touching the device.",
)
@click.pass_context
def cmd_disable(
    ctx: click.Context,
    preset: str,
    extra_packages: tuple[str, ...],
    dry_run: bool,
) -> None:
    disable.run(
        device=ctx.obj.get("device"),
        adb_path=ctx.obj.get("adb_path"),
        preset=preset,
        extra_packages=list(extra_packages),
        dry_run=dry_run,
        action="disable",
    )


@main.command(
    "enable",
    context_settings=CONTEXT_SETTINGS,
    help="Re-enable system packages that were previously disabled.",
)
@click.option(
    "-p", "--preset", default="default", show_default=True,
    help="Preset name or YAML path (same format as 'disable').",
)
@click.option(
    "--package", "extra_packages", multiple=True, metavar="PKG",
    help="Additional package to enable (repeatable).",
)
@click.option(
    "--dry-run", is_flag=True,
    help="Print what would be enabled without touching the device.",
)
@click.pass_context
def cmd_enable(
    ctx: click.Context,
    preset: str,
    extra_packages: tuple[str, ...],
    dry_run: bool,
) -> None:
    disable.run(
        device=ctx.obj.get("device"),
        adb_path=ctx.obj.get("adb_path"),
        preset=preset,
        extra_packages=list(extra_packages),
        dry_run=dry_run,
        action="enable",
    )


# ---------------------------------------------------------------------------
# cleanup
# ---------------------------------------------------------------------------


@main.command(
    "cleanup",
    context_settings=CONTEXT_SETTINGS,
    help="Reset device identifiers (android_id, advertising_id, GSF ID, accounts).",
)
@click.option(
    "-p", "--preset", default="default", show_default=True,
    help="Preset name or YAML path.",
)
@click.option(
    "--dry-run", is_flag=True,
    help="Print actions without touching the device.",
)
@click.option(
    "--reboot", is_flag=True,
    help="Reboot the device after cleanup so new identifiers are generated.",
)
@click.pass_context
def cmd_cleanup(
    ctx: click.Context,
    preset: str,
    dry_run: bool,
    reboot: bool,
) -> None:
    cleanup.run(
        device=ctx.obj.get("device"),
        adb_path=ctx.obj.get("adb_path"),
        preset=preset,
        dry_run=dry_run,
        reboot=reboot,
    )


# ---------------------------------------------------------------------------
# apk (group)
# ---------------------------------------------------------------------------


@main.group(
    "apk",
    context_settings=CONTEXT_SETTINGS,
    help="Download and install APKs from F-Droid (uses index-v2.json).",
)
def cmd_apk() -> None:
    pass


@cmd_apk.command(
    "install",
    context_settings=CONTEXT_SETTINGS,
    help="Download and install APKs from F-Droid.",
)
@click.option(
    "-p", "--preset", default="default", show_default=True,
    help="Preset name or YAML path that lists package IDs.",
)
@click.option(
    "--package", "extra_packages", multiple=True, metavar="ID",
    help="Additional F-Droid package ID to install (repeatable).",
)
@click.option(
    "--apk-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=Path("./fdroid_apks"), show_default=True,
    help="Directory used to cache downloaded APKs.",
)
@click.option(
    "--keep-cache/--no-keep-cache", default=True, show_default=True,
    help="Keep downloaded APKs in the cache directory after install.",
)
@click.option(
    "--max-download-concurrency", type=int, default=5, show_default=True,
    help="Maximum number of parallel APK downloads.",
)
@click.option(
    "--max-install-concurrency", type=int, default=3, show_default=True,
    help="Maximum number of parallel ADB installs.",
)
@click.option(
    "--repo-url", default="https://f-droid.org/repo", show_default=True,
    help="F-Droid repo base URL.",
)
@click.option(
    "--no-verify", is_flag=True,
    help="Skip SHA-256 verification (not recommended).",
)
@click.option(
    "--dry-run", is_flag=True,
    help="Only resolve versions and print what would be downloaded/installed.",
)
@click.pass_context
def cmd_apk_install(
    ctx: click.Context,
    preset: str,
    extra_packages: tuple[str, ...],
    apk_dir: Path,
    keep_cache: bool,
    max_download_concurrency: int,
    max_install_concurrency: int,
    repo_url: str,
    no_verify: bool,
    dry_run: bool,
) -> None:
    apk_install.run(
        device=ctx.obj.get("device"),
        adb_path=ctx.obj.get("adb_path"),
        preset=preset,
        extra_packages=list(extra_packages),
        apk_dir=apk_dir,
        keep_cache=keep_cache,
        max_download_concurrency=max_download_concurrency,
        max_install_concurrency=max_install_concurrency,
        repo_url=repo_url,
        verify=not no_verify,
        dry_run=dry_run,
    )


# ---------------------------------------------------------------------------
# prop (group)
# ---------------------------------------------------------------------------


@main.group(
    "prop",
    context_settings=CONTEXT_SETTINGS,
    help="Manage build.prop on Genymotion devices (apply / dump / diff fingerprints).",
)
def cmd_prop() -> None:
    pass


@cmd_prop.command(
    "apply",
    context_settings=CONTEXT_SETTINGS,
    help="Apply a YAML fingerprint profile to all relevant build.prop files.",
)
@click.option(
    "--profile", required=True, metavar="NAME|PATH",
    help="Built-in profile name (e.g. samsung_s10) or path to a YAML file.",
)
@click.option(
    "--backup-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="Directory for build.prop backups (default: ./build_prop_backups/<timestamp>).",
)
@click.option(
    "--reboot", is_flag=True,
    help="Reboot the device after applying changes (recommended).",
)
@click.option(
    "--no-comments/--comments", default=False, show_default=True,
    help="Drop comment lines from build.prop instead of preserving them.",
)
@click.option(
    "--dry-run", is_flag=True,
    help="Show what would be changed without modifying the device.",
)
@click.pass_context
def cmd_prop_apply(
    ctx: click.Context,
    profile: str,
    backup_dir: Path | None,
    reboot: bool,
    no_comments: bool,
    dry_run: bool,
) -> None:
    build_prop.apply(
        device=ctx.obj.get("device"),
        adb_path=ctx.obj.get("adb_path"),
        profile=profile,
        backup_dir=backup_dir,
        reboot=reboot,
        preserve_comments=not no_comments,
        dry_run=dry_run,
    )


@cmd_prop.command(
    "dump",
    context_settings=CONTEXT_SETTINGS,
    help="Pull every build.prop the toolkit cares about into a local directory.",
)
@click.option(
    "-o", "--output",
    type=click.Path(file_okay=False, path_type=Path),
    default=Path("./build_prop_dump"), show_default=True,
    help="Output directory.",
)
@click.pass_context
def cmd_prop_dump(ctx: click.Context, output: Path) -> None:
    build_prop.dump(
        device=ctx.obj.get("device"),
        adb_path=ctx.obj.get("adb_path"),
        output_dir=output,
    )


@cmd_prop.command(
    "diff",
    context_settings=CONTEXT_SETTINGS,
    help="Diff a YAML profile against the values currently on the device.",
)
@click.option(
    "--profile", required=True, metavar="NAME|PATH",
    help="Profile name or path to YAML.",
)
@click.pass_context
def cmd_prop_diff(ctx: click.Context, profile: str) -> None:
    build_prop.diff(
        device=ctx.obj.get("device"),
        adb_path=ctx.obj.get("adb_path"),
        profile=profile,
    )


if __name__ == "__main__":  # pragma: no cover
    main()
