"""'cleanup' sub-command — reset Android identifiers.

Reproduces the behaviour of the original ``id_cleanup.sh`` /
``id_cleanup.py`` but is configuration-driven: the list of secure
settings, system files and packages to clear lives in a YAML preset
(under :mod:`geny_adb.presets`).
"""

from __future__ import annotations

from typing import Any

from geny_adb.core.adb import AdbClient
from geny_adb.core.config import resolve_preset
from geny_adb.core.exceptions import AdbError, GenyAdbError
from geny_adb.core.logging import get_logger

_log = get_logger("commands.cleanup")


def _ensure_list(node: Any, *, label: str) -> list[str]:
    if node is None:
        return []
    if not isinstance(node, list):
        raise GenyAdbError(f"preset key {label!r} must be a list, got {type(node).__name__}")
    out: list[str] = []
    for item in node:
        if not isinstance(item, str):
            raise GenyAdbError(f"{label}: list items must be strings, got {item!r}")
        item = item.strip()
        if item:
            out.append(item)
    return out


def _delete_secure_setting(client: AdbClient, setting: str) -> bool:
    try:
        client.shell(["settings", "delete", "secure", setting])
    except AdbError as exc:
        _log.error("failed to delete secure setting %s: %s", setting, exc.stderr.strip())
        return False
    _log.info("deleted secure setting: %s", setting)
    return True


def _remove_file(client: AdbClient, path: str) -> bool:
    # Use 'rm -f' so missing files are silently ignored; quote the path
    # via list args so spaces / special chars do not break anything.
    try:
        client.shell(["rm", "-f", path])
    except AdbError as exc:
        _log.error("failed to rm %s: %s", path, exc.stderr.strip())
        return False
    _log.info("removed file: %s", path)
    return True


def _clear_package(client: AdbClient, package: str) -> bool:
    try:
        output = client.shell(["pm", "clear", package])
    except AdbError as exc:
        _log.error("failed to clear %s: %s", package, exc.stderr.strip())
        return False
    if "Success" in output:
        _log.info("cleared package data: %s", package)
        return True
    _log.warning("pm clear %s returned: %s", package, output.strip())
    return False


def run(
    *,
    device: str | None,
    adb_path: str | None,
    preset: str,
    dry_run: bool,
    reboot: bool,
) -> None:
    """Execute the cleanup operation.

    Args:
        device: Device serial (``None`` to auto-select).
        adb_path: Override of the ``adb`` executable.
        preset: Preset name or YAML path.
        dry_run: When ``True`` only the planned actions are printed.
        reboot: When ``True`` the device is rebooted after cleanup so
            Android regenerates the ``android_id`` / SSAID.
    """
    _log.trace(  # type: ignore[attr-defined]
        "cleanup.run: device=%s preset=%s dry_run=%s reboot=%s",
        device, preset, dry_run, reboot,
    )
    cfg = resolve_preset(preset, kind="cleanup")
    secure_settings = _ensure_list(cfg.get("secure_settings"), label="secure_settings")
    files_to_remove = _ensure_list(cfg.get("remove_files"), label="remove_files")
    packages_to_clear = _ensure_list(cfg.get("clear_packages"), label="clear_packages")
    _log.trace(  # type: ignore[attr-defined]
        "cleanup plan resolved: secure_settings=%s files=%s packages=%s",
        secure_settings, files_to_remove, packages_to_clear,
    )

    _log.info(
        "cleanup plan: %d secure_settings, %d files, %d packages, reboot=%s",
        len(secure_settings),
        len(files_to_remove),
        len(packages_to_clear),
        reboot,
    )

    if dry_run:
        _log.info("[dry-run] no device changes will be made")
        for s in secure_settings:
            print(f"settings delete secure {s}")
        for f in files_to_remove:
            print(f"rm -f {f}")
        for p in packages_to_clear:
            print(f"pm clear {p}")
        if reboot:
            print("reboot")
        return

    client = AdbClient(device, adb_path=adb_path)

    # Genymotion always lets us promote adbd to root; do so once.
    try:
        client.root()
    except AdbError as exc:
        _log.warning("adb root failed; continuing without root: %s", exc)

    for setting in secure_settings:
        _log.trace("cleanup: secure setting %s", setting)  # type: ignore[attr-defined]
        _delete_secure_setting(client, setting)

    for path in files_to_remove:
        _log.trace("cleanup: file %s", path)  # type: ignore[attr-defined]
        _remove_file(client, path)

    for package in packages_to_clear:
        _log.trace("cleanup: package %s", package)  # type: ignore[attr-defined]
        _clear_package(client, package)

    if reboot:
        _log.info("rebooting %s to regenerate identifiers...", client.serial)
        client.reboot(wait=True)
        _log.info("reboot complete")
    else:
        _log.info("cleanup complete (skip --reboot if you don't want it)")
