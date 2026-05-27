"""'disable' / 'enable' sub-command — bulk package state toggling.

Wraps ``pm disable-user --user 0`` (and the matching ``enable``) and
verifies the new state by re-querying the device.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from geny_adb.core.adb import AdbClient
from geny_adb.core.config import resolve_preset
from geny_adb.core.exceptions import AdbError, GenyAdbError
from geny_adb.core.logging import get_logger

_log = get_logger("commands.disable")

Action = Literal["disable", "enable"]


def _resolve_packages(preset: str, extras: Iterable[str]) -> list[str]:
    """Merge the preset list with extras, deduplicating while preserving order."""
    data = resolve_preset(preset, kind="disable")
    raw = data.get("packages") or []
    if not isinstance(raw, list):
        raise GenyAdbError(f"preset {preset!r} 'packages' must be a list")

    seen: set[str] = set()
    merged: list[str] = []
    for pkg in [*raw, *extras]:
        if not isinstance(pkg, str):
            raise GenyAdbError(f"package entries must be strings, got {pkg!r}")
        pkg = pkg.strip()
        if pkg and pkg not in seen:
            seen.add(pkg)
            merged.append(pkg)
    return merged


def _toggle(client: AdbClient, package: str, *, action: Action) -> bool:
    """Disable/enable a single package and return whether the new state holds."""
    verb = "disable-user" if action == "disable" else "enable"
    args = ["pm", verb]
    if action == "disable":
        args += ["--user", "0"]
    args.append(package)

    try:
        output = client.shell(args)
    except AdbError as exc:
        _log.error("pm %s failed for %s: %s", verb, package, exc.stderr.strip() or exc.stdout.strip())
        return False

    output_lower = output.lower()
    expected = "disabled" if action == "disable" else "enabled"
    success = expected in output_lower or "new state:" in output_lower or "success" in output_lower

    # Verify via 'pm list packages -d'
    actually_disabled = client.is_package_disabled(package)
    if action == "disable" and not actually_disabled:
        _log.warning("pm reported success but %s is still enabled", package)
        return False
    if action == "enable" and actually_disabled:
        _log.warning("pm reported success but %s is still disabled", package)
        return False

    if success:
        _log.info("%s %sd", package, action)
    else:
        _log.warning("%s: unexpected pm output: %s", package, output.strip())
    return success


def run(
    *,
    device: str | None,
    adb_path: str | None,
    preset: str,
    extra_packages: list[str],
    dry_run: bool,
    action: Action,
) -> None:
    """Execute the disable/enable batch operation.

    Args:
        device: Device serial (``None`` to auto-select).
        adb_path: Optional override of the ``adb`` executable.
        preset: Preset name or YAML path.
        extra_packages: Additional package names supplied on the CLI.
        dry_run: When ``True`` we only print the resolved list.
        action: ``"disable"`` or ``"enable"``.
    """
    _log.trace(  # type: ignore[attr-defined]
        "disable.run: device=%s preset=%s extras=%s dry_run=%s action=%s",
        device, preset, extra_packages, dry_run, action,
    )
    packages = _resolve_packages(preset, extra_packages)
    _log.info("resolved %d package(s) for action=%s preset=%s", len(packages), action, preset)
    for pkg in packages:
        _log.debug("  - %s", pkg)

    if dry_run:
        _log.info("[dry-run] no device changes will be made")
        for pkg in packages:
            print(pkg)
        return

    client = AdbClient(device, adb_path=adb_path)
    successes = 0
    for pkg in packages:
        _log.trace("processing package %s", pkg)  # type: ignore[attr-defined]
        installed = client.is_package_installed(pkg)
        if not installed:
            _log.warning("skipping %s (not installed)", pkg)
            continue
        if _toggle(client, pkg, action=action):
            successes += 1

    _log.info("done: %d/%d packages %sd", successes, len(packages), action)
