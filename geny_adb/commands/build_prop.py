"""'prop' sub-command — read / apply / diff build.prop fingerprints.

Major upgrades over the legacy ``ff.py`` / ``build.prop_mod.py``:

* Modifications **preserve original comments and line order**. Lines
  that match a known key are rewritten in place; new keys are appended
  in a clearly labelled block at the end of the file.
* Profiles are loaded from YAML (see ``profiles/samsung_s10.yaml``),
  not hard-coded.
* Every change is staged inside an isolated temp directory; on success
  the file is pushed back and ``chmod 644`` is reapplied.
* A ``diff`` sub-command shows what would change without touching the
  device, and ``dump`` mirrors every relevant build.prop into a local
  directory for inspection.
"""

from __future__ import annotations

import datetime as dt
import shutil
import tempfile
from pathlib import Path
from typing import Any

from geny_adb.core.adb import AdbClient
from geny_adb.core.config import resolve_profile
from geny_adb.core.exceptions import AdbError, GenyAdbError
from geny_adb.core.logging import get_logger

_log = get_logger("commands.build_prop")


DEFAULT_BUILD_PROP_PATHS: list[str] = [
    "/system/build.prop",
    "/system/vendor/build.prop",
    "/system/vendor/odm/etc/build.prop",
    "/system/vendor/odm_dlkm/etc/build.prop",
    "/system/vendor/vendor_dlkm/etc/build.prop",
    "/system/system_ext/etc/build.prop",
    "/system/system_dlkm/etc/build.prop",
    "/system/product/etc/build.prop",
]


# ---------------------------------------------------------------------------
# build.prop line-level patcher
# ---------------------------------------------------------------------------


def _patch_text(
    original: str,
    properties: dict[str, str],
    *,
    preserve_comments: bool = True,
    block_label: str = "added by geny-adb",
) -> tuple[str, dict[str, str | None]]:
    """Return ``(new_text, changes)`` for a build.prop body.

    Existing ``key=value`` lines are rewritten in place, preserving the
    file's comment lines and ordering. Properties that were not present
    are appended to a clearly delimited block at the end.

    Args:
        original: The current content of the build.prop file.
        properties: Mapping of property keys to the desired values.
        preserve_comments: When ``False`` comment lines are dropped.
        block_label: Header used for the appended block.

    Returns:
        A pair ``(new_text, changes)`` where ``changes[key]`` is the
        previous value (``None`` if the key was newly added).
    """
    remaining = dict(properties)
    changes: dict[str, str | None] = {}
    new_lines: list[str] = []

    for raw in original.splitlines():
        stripped = raw.strip()

        if not stripped:
            new_lines.append(raw)
            continue

        if stripped.startswith("#"):
            if preserve_comments:
                new_lines.append(raw)
            continue

        if "=" not in stripped:
            new_lines.append(raw)
            continue

        key, _, current_value = stripped.partition("=")
        key = key.strip()

        if key in remaining:
            new_value = remaining.pop(key)
            if new_value != current_value:
                changes[key] = current_value
                new_lines.append(f"{key}={new_value}")
            else:
                new_lines.append(raw)
        else:
            new_lines.append(raw)

    if remaining:
        if new_lines and new_lines[-1].strip():
            new_lines.append("")
        ts = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
        new_lines.append(f"# --- {block_label} @ {ts} ---")
        for key, value in remaining.items():
            new_lines.append(f"{key}={value}")
            changes[key] = None

    new_text = "\n".join(new_lines)
    if not new_text.endswith("\n"):
        new_text += "\n"
    return new_text, changes


def _parse_prop(text: str) -> dict[str, str]:
    """Parse a build.prop body into a flat ``{key: value}`` mapping."""
    result: dict[str, str] = {}
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        result[key.strip()] = value
    return result


# ---------------------------------------------------------------------------
# Profile loading
# ---------------------------------------------------------------------------


def _load_profile(profile: str) -> tuple[dict[str, str], dict[str, dict[str, str]], list[str]]:
    """Return ``(common, per_file, paths)`` extracted from a profile YAML.

    Profile schema (see ``profiles/samsung_s10.yaml``):

    .. code-block:: yaml

       name: Samsung Galaxy S10
       paths:
         - /system/build.prop
         - /system/vendor/build.prop
       common:
         ro.product.model: SM-G973F
         ...
       per_file:
         /system/vendor/build.prop:
           ro.product.vendor.model: SM-G973F
    """
    data = resolve_profile(profile)
    common_raw: Any = data.get("common") or {}
    per_file_raw: Any = data.get("per_file") or {}
    paths_raw: Any = data.get("paths") or DEFAULT_BUILD_PROP_PATHS

    if not isinstance(common_raw, dict):
        raise GenyAdbError("profile 'common' must be a mapping")
    if not isinstance(per_file_raw, dict):
        raise GenyAdbError("profile 'per_file' must be a mapping")
    if not isinstance(paths_raw, list):
        raise GenyAdbError("profile 'paths' must be a list")

    common: dict[str, str] = {str(k): str(v) for k, v in common_raw.items()}
    per_file: dict[str, dict[str, str]] = {}
    for path, mapping in per_file_raw.items():
        if not isinstance(mapping, dict):
            raise GenyAdbError(f"profile per_file[{path!r}] must be a mapping")
        per_file[str(path)] = {str(k): str(v) for k, v in mapping.items()}

    paths: list[str] = [str(p) for p in paths_raw]
    return common, per_file, paths


# ---------------------------------------------------------------------------
# Public command entry-points
# ---------------------------------------------------------------------------


def apply(
    *,
    device: str | None,
    adb_path: str | None,
    profile: str,
    backup_dir: Path | None,
    reboot: bool,
    preserve_comments: bool,
    dry_run: bool,
) -> None:
    """Apply *profile* to every relevant build.prop on the device.

    Args:
        device: Device serial (auto-select when ``None``).
        adb_path: Optional ADB binary override.
        profile: Profile name or YAML path.
        backup_dir: Where to store the original build.prop copies.
        reboot: When ``True`` the device is rebooted after the rewrite.
        preserve_comments: Forwarded to :func:`_patch_text`.
        dry_run: When ``True`` only print the planned changes.
    """
    _log.trace(  # type: ignore[attr-defined]
        "build_prop.apply: device=%s profile=%s backup_dir=%s reboot=%s preserve_comments=%s dry_run=%s",
        device, profile, backup_dir, reboot, preserve_comments, dry_run,
    )
    common, per_file, paths = _load_profile(profile)
    _log.info("loaded profile %s (paths=%d, common=%d)", profile, len(paths), len(common))
    _log.trace("profile paths: %s", paths)  # type: ignore[attr-defined]
    _log.trace("profile per_file overrides for: %s", sorted(per_file.keys()))  # type: ignore[attr-defined]

    if dry_run:
        client = AdbClient(device, adb_path=adb_path)
        _diff_against_device(client, paths, common, per_file)
        return

    if backup_dir is None:
        backup_dir = Path("build_prop_backups") / dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir.mkdir(parents=True, exist_ok=True)
    _log.info("backups will be stored in %s", backup_dir)

    client = AdbClient(device, adb_path=adb_path)
    try:
        client.root()
        client.remount()
    except AdbError as exc:
        raise GenyAdbError(
            "adb root/remount failed; this command only works on Genymotion-like "
            f"emulators with userdebug builds: {exc}"
        ) from exc

    with tempfile.TemporaryDirectory(prefix="geny-adb-") as tmp:
        tmp_dir = Path(tmp)
        for remote in paths:
            _process_single_file(
                client,
                remote=remote,
                common=common,
                per_file=per_file.get(remote, {}),
                tmp_dir=tmp_dir,
                backup_dir=backup_dir,
                preserve_comments=preserve_comments,
            )

    if reboot:
        _log.info("rebooting device to apply fingerprint changes...")
        client.reboot(wait=True)
        _log.info("reboot complete; verifying ro.build.fingerprint...")
        _log.info("ro.build.fingerprint=%s", client.getprop("ro.build.fingerprint"))


def _process_single_file(
    client: AdbClient,
    *,
    remote: str,
    common: dict[str, str],
    per_file: dict[str, str],
    tmp_dir: Path,
    backup_dir: Path,
    preserve_comments: bool,
) -> None:
    _log.trace(  # type: ignore[attr-defined]
        "_process_single_file: remote=%s common=%d per_file=%d preserve_comments=%s",
        remote, len(common), len(per_file), preserve_comments,
    )
    local = tmp_dir / Path(remote).name
    try:
        client.pull(remote, local)
    except AdbError as exc:
        _log.warning("skipping %s (pull failed): %s", remote, exc.stderr.strip())
        return

    # Backup
    sanitized = remote.strip("/").replace("/", "_")
    backup_path = backup_dir / f"{sanitized}.orig"
    shutil.copy2(local, backup_path)

    body = local.read_text(encoding="utf-8")
    merged = {**per_file, **common}  # per_file values shadow common
    new_body, changes = _patch_text(body, merged, preserve_comments=preserve_comments)

    if not changes:
        _log.info("%s: no changes required", remote)
        return

    _log.info("%s: %d key(s) changed", remote, len(changes))
    for key, previous in changes.items():
        _log.debug("    %s: %r -> %r", key, previous, merged[key])

    local.write_text(new_body, encoding="utf-8")
    try:
        client.push(local, remote)
        client.chmod(remote, "644")
    except AdbError as exc:
        raise GenyAdbError(f"failed to push modified {remote}: {exc}") from exc


def dump(
    *,
    device: str | None,
    adb_path: str | None,
    output_dir: Path,
) -> None:
    """Pull every relevant build.prop file into *output_dir*."""
    output_dir.mkdir(parents=True, exist_ok=True)
    client = AdbClient(device, adb_path=adb_path)
    for remote in DEFAULT_BUILD_PROP_PATHS:
        sanitized = remote.strip("/").replace("/", "_")
        local = output_dir / sanitized
        try:
            client.pull(remote, local)
        except AdbError as exc:
            _log.warning("skip %s (pull failed): %s", remote, exc.stderr.strip())
            continue
        _log.info("pulled %s -> %s", remote, local)


def diff(
    *,
    device: str | None,
    adb_path: str | None,
    profile: str,
) -> None:
    """Print the keys that differ between *profile* and the device."""
    common, per_file, paths = _load_profile(profile)
    client = AdbClient(device, adb_path=adb_path)
    _diff_against_device(client, paths, common, per_file)


def _diff_against_device(
    client: AdbClient,
    paths: list[str],
    common: dict[str, str],
    per_file: dict[str, dict[str, str]],
) -> None:
    for remote in paths:
        merged = {**per_file.get(remote, {}), **common}
        try:
            body = client.shell(["cat", remote])
        except AdbError:
            _log.warning("%s: cannot read (skipping)", remote)
            continue
        current = _parse_prop(body)
        changed: list[tuple[str, str, str]] = []
        for key, desired in merged.items():
            actual = current.get(key)
            if actual != desired:
                changed.append((key, actual or "<absent>", desired))
        if not changed:
            _log.info("%s: matches profile", remote)
            continue
        _log.info("%s: %d key(s) differ from profile", remote, len(changed))
        for key, actual, desired in changed:
            _log.info("  %s: %s  ->  %s", key, actual, desired)
