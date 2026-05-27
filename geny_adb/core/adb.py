"""ADB client wrapper used by every geny-adb command.

The class hides three sources of repeated boilerplate that used to live
in the original scripts:

1. Locating the ``adb`` binary and verifying that it is on ``$PATH``.
2. Selecting a single connected device (with optional ``--device``
   override and helpful error messages when zero/many devices are
   attached).
3. Running shell/pull/push/chmod/root/remount commands and surfacing
   failures as :class:`~geny_adb.core.exceptions.AdbError` with the full
   captured output.

The client is deliberately small and synchronous; the F-Droid installer
uses :mod:`asyncio.subprocess` directly for parallelism since it is the
only command that benefits from concurrency.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from geny_adb.core.exceptions import (
    AdbError,
    DeviceNotFoundError,
    GenyAdbError,
    MultipleDevicesError,
)
from geny_adb.core.logging import get_logger

_log = get_logger("core.adb")


@dataclass(frozen=True, slots=True)
class CommandResult:
    """Outcome of a single ADB invocation.

    Attributes:
        returncode: The child process exit status.
        stdout: Captured standard output (decoded as UTF-8, ``replace``).
        stderr: Captured standard error (decoded as UTF-8, ``replace``).
        cmd: The full command-line, joined for display.
    """

    returncode: int
    stdout: str
    stderr: str
    cmd: str


class AdbClient:
    """High-level wrapper around the ``adb`` binary for a single device.

    Args:
        serial: Optional device serial. When ``None`` the client picks
            the only connected device or raises
            :class:`MultipleDevicesError` if several are attached.
        adb_path: Override the ``adb`` executable (defaults to the one
            on ``$PATH``).
        timeout: Default timeout, in seconds, applied to every command.
    """

    def __init__(
        self,
        serial: str | None = None,
        *,
        adb_path: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._adb = adb_path or shutil.which("adb") or "adb"
        if shutil.which(self._adb) is None and not Path(self._adb).exists():
            raise GenyAdbError(
                f"adb executable not found (looked for {self._adb!r}); install Android "
                "Platform Tools and ensure 'adb' is on PATH"
            )
        self.timeout = timeout
        _log.trace("AdbClient.__init__: serial=%r adb_path=%r timeout=%s", serial, adb_path, timeout)  # type: ignore[attr-defined]
        self.serial: str = serial or self._auto_select_serial()
        _log.debug("AdbClient bound to device %s via %s (timeout=%.1fs)", self.serial, self._adb, timeout)

    # ------------------------------------------------------------------
    # Device discovery
    # ------------------------------------------------------------------

    @classmethod
    def list_devices(cls, *, adb_path: str | None = None) -> list[str]:
        """Return the serials of every device currently in ``device`` state.

        Devices reported as ``offline``, ``unauthorized`` or ``no permissions``
        are intentionally filtered out: they are unusable for the rest of
        the toolkit.
        """
        adb = adb_path or shutil.which("adb") or "adb"
        _log.trace("list_devices: invoking %r devices", adb)  # type: ignore[attr-defined]
        result = subprocess.run(
            [adb, "devices"],
            capture_output=True,
            text=True,
            check=False,
        )
        _log.trace(  # type: ignore[attr-defined]
            "list_devices raw output (rc=%d):\nstdout=%r\nstderr=%r",
            result.returncode, result.stdout, result.stderr,
        )
        if result.returncode != 0:
            raise AdbError(
                cmd=f"{adb} devices",
                returncode=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
            )
        serials: list[str] = []
        for line in result.stdout.splitlines()[1:]:
            stripped = line.strip()
            if not stripped:
                continue
            parts = stripped.split()
            if len(parts) >= 2 and parts[1] == "device":
                serials.append(parts[0])
        _log.debug("list_devices: found %d ready device(s): %s", len(serials), serials)
        return serials

    def _auto_select_serial(self) -> str:
        devices = self.list_devices(adb_path=self._adb)
        if not devices:
            raise DeviceNotFoundError(
                "no ADB devices in 'device' state; start your Genymotion VM and "
                "make sure 'adb devices' lists it"
            )
        if len(devices) > 1:
            raise MultipleDevicesError(devices)
        return devices[0]

    # ------------------------------------------------------------------
    # Low-level command execution
    # ------------------------------------------------------------------

    def run(
        self,
        args: Sequence[str],
        *,
        check: bool = True,
        timeout: float | None = None,
        input_text: str | None = None,
    ) -> CommandResult:
        """Run ``adb -s <serial> <args...>`` and capture the output.

        Args:
            args: The arguments after the device flag. Pass them as a
                list (e.g. ``["shell", "getprop", "ro.build.fingerprint"]``)
                so the caller never needs ``shell=True``.
            check: When ``True`` (the default) a non-zero exit status
                raises :class:`AdbError`.
            timeout: Override the default timeout for this invocation only.
            input_text: Optional UTF-8 string fed to the child's stdin.

        Returns:
            A :class:`CommandResult` with the captured output.
        """
        cmd = [self._adb, "-s", self.serial, *args]
        printable = " ".join(cmd)
        _log.debug("exec: %s", printable)
        _log.trace(  # type: ignore[attr-defined]
            "exec: argv=%r timeout=%s input=%r",
            cmd,
            timeout if timeout is not None else self.timeout,
            (input_text[:80] + "...") if input_text and len(input_text) > 80 else input_text,
        )
        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout if timeout is not None else self.timeout,
                input=input_text,
            )
        except subprocess.TimeoutExpired as exc:
            raise AdbError(
                cmd=printable,
                returncode=124,
                stdout=exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                stderr=f"timeout after {exc.timeout}s",
            ) from exc
        result = CommandResult(
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            cmd=printable,
        )
        _log.trace(  # type: ignore[attr-defined]
            "exec result: rc=%d stdout_len=%d stderr_len=%d",
            result.returncode, len(result.stdout), len(result.stderr),
        )
        if completed.stdout:
            _log.trace("exec stdout:\n%s", completed.stdout)  # type: ignore[attr-defined]
        if completed.stderr:
            _log.trace("exec stderr:\n%s", completed.stderr)  # type: ignore[attr-defined]
        if check and completed.returncode != 0:
            raise AdbError(
                cmd=printable,
                returncode=completed.returncode,
                stdout=completed.stdout,
                stderr=completed.stderr,
            )
        return result

    def shell(
        self,
        args: Sequence[str] | str,
        *,
        check: bool = True,
        timeout: float | None = None,
    ) -> str:
        """Run ``adb shell <args>`` and return decoded stdout.

        When *args* is a list it is forwarded to ``adb shell`` verbatim,
        keeping argument boundaries intact. When *args* is a string the
        caller is responsible for quoting (this overload is reserved for
        pipelines like ``"pm list packages | grep foo"``).
        """
        if isinstance(args, str):
            payload: list[str] = ["shell", args]
        else:
            payload = ["shell", *args]
        return self.run(payload, check=check, timeout=timeout).stdout

    # ------------------------------------------------------------------
    # Higher-level helpers shared across commands
    # ------------------------------------------------------------------

    def root(self) -> None:
        """Restart ``adbd`` with root privileges (no-op when already root)."""
        result = self.run(["root"], check=False)
        # `adb root` prints "adbd is already running as root" on success too.
        combined = (result.stdout + result.stderr).lower()
        if "cannot run as root" in combined or "production" in combined:
            raise AdbError(
                cmd=result.cmd,
                returncode=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
            )
        _log.info("adbd running as root on %s", self.serial)

    def remount(self) -> None:
        """Re-mount system partitions read-write (Genymotion only)."""
        self.run(["remount"])
        _log.info("system partitions remounted rw on %s", self.serial)

    def wait_for_device(self, *, timeout: float = 180.0) -> None:
        """Block until the device returns to the ``device`` state."""
        self.run(["wait-for-device"], timeout=timeout)
        _log.info("device %s is online", self.serial)

    def reboot(self, *, wait: bool = True, wait_timeout: float = 180.0) -> None:
        """Reboot the device.

        Args:
            wait: When ``True`` the call also waits for the device to
                come back online and ``sys.boot_completed`` to be set.
            wait_timeout: Maximum number of seconds to wait for boot.
        """
        self.run(["reboot"])
        _log.info("reboot signal sent to %s", self.serial)
        if not wait:
            return
        self.wait_for_device(timeout=wait_timeout)
        # Wait for sys.boot_completed=1 with a basic polling loop.
        import time

        start = time.monotonic()
        while time.monotonic() - start < wait_timeout:
            try:
                value = self.shell(["getprop", "sys.boot_completed"]).strip()
            except AdbError:
                value = ""
            if value == "1":
                _log.info("device %s reports sys.boot_completed=1", self.serial)
                return
            time.sleep(2.0)
        raise AdbError(
            cmd="getprop sys.boot_completed",
            returncode=124,
            stdout="",
            stderr=f"device did not finish booting within {wait_timeout}s",
        )

    def pull(self, remote: str, local: str | Path) -> None:
        """``adb pull`` a file from the device."""
        self.run(["pull", remote, str(local)])

    def push(self, local: str | Path, remote: str) -> None:
        """``adb push`` a file to the device."""
        self.run(["push", str(local), remote])

    def chmod(self, remote: str, mode: str = "644") -> None:
        """``chmod <mode> <remote>`` on the device."""
        self.shell(["chmod", mode, remote])

    # ------------------------------------------------------------------
    # Convenience: bulk getprop
    # ------------------------------------------------------------------

    def getprop_all(self) -> dict[str, str]:
        """Return every system property in a single ``getprop`` call.

        The legacy ``adb_info.py`` invoked ``getprop <key>`` ~30 times,
        which is dramatically slower than one ``getprop`` parse. The
        output format is ``[key]: [value]`` per line; values that span
        multiple lines are dropped (they are extremely rare and never
        useful for fingerprinting).
        """
        _log.trace("getprop_all: requesting full property table")  # type: ignore[attr-defined]
        raw = self.shell(["getprop"])
        props: dict[str, str] = {}
        for line in raw.splitlines():
            if not line.startswith("["):
                continue
            try:
                key_part, value_part = line.split("]: [", 1)
            except ValueError:
                continue
            key = key_part.lstrip("[")
            value = value_part.rstrip("]")
            props[key] = value
        _log.debug("getprop_all: parsed %d properties", len(props))
        return props

    def getprop(self, key: str) -> str:
        """Return a single property; empty string when unset."""
        return self.shell(["getprop", key]).strip()

    # ------------------------------------------------------------------
    # Package helpers
    # ------------------------------------------------------------------

    def list_packages(self, *, only_disabled: bool = False) -> list[str]:
        """Return installed package names.

        Args:
            only_disabled: When ``True`` we add ``-d`` so the device
                only lists disabled packages.
        """
        flag = ["-d"] if only_disabled else []
        raw = self.shell(["pm", "list", "packages", *flag])
        return [line.removeprefix("package:").strip() for line in raw.splitlines() if line.strip()]

    def is_package_installed(self, pkg: str) -> bool:
        """Return whether the *pkg* is currently installed."""
        return pkg in self.list_packages()

    def is_package_disabled(self, pkg: str) -> bool:
        """Return whether the *pkg* is currently in the disabled set."""
        return pkg in self.list_packages(only_disabled=True)

    def install_apk(self, apk_path: str | Path, *, replace: bool = True) -> CommandResult:
        """Install an APK on the device. ``replace`` toggles ``-r``."""
        flags = []
        if replace:
            flags.extend(["-r", "-d"])
        return self.run(["install", *flags, str(apk_path)])

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"AdbClient(serial={self.serial!r})"


def select_clients(
    serials: Iterable[str] | None,
    *,
    adb_path: str | None = None,
    timeout: float = 60.0,
) -> list[AdbClient]:
    """Materialise an :class:`AdbClient` for each requested serial.

    Passing ``None`` falls back to a single client that auto-selects the
    only connected device (matching the behaviour of the legacy
    scripts). Passing the literal string ``"all"`` selects every
    currently-connected device.
    """
    if serials is None:
        return [AdbClient(adb_path=adb_path, timeout=timeout)]

    serial_list = list(serials)
    if serial_list == ["all"]:
        all_serials = AdbClient.list_devices(adb_path=adb_path)
        if not all_serials:
            raise DeviceNotFoundError("no ADB devices in 'device' state")
        return [AdbClient(s, adb_path=adb_path, timeout=timeout) for s in all_serials]

    return [AdbClient(s, adb_path=adb_path, timeout=timeout) for s in serial_list]
