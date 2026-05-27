"""Typed exception hierarchy used throughout geny-adb."""

from __future__ import annotations


class GenyAdbError(Exception):
    """Base class for every error raised by this package."""


class AdbError(GenyAdbError):
    """An ADB invocation failed.

    Attributes:
        cmd: The full command-line that was executed (already joined for display).
        returncode: The exit status reported by the child process.
        stdout: Captured standard output (decoded text).
        stderr: Captured standard error (decoded text).
    """

    def __init__(
        self,
        cmd: str,
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        self.cmd = cmd
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        message = (
            f"adb command failed ({returncode}): {cmd}\n"
            f"  stdout: {stdout.strip()!r}\n"
            f"  stderr: {stderr.strip()!r}"
        )
        super().__init__(message)


class DeviceNotFoundError(GenyAdbError):
    """No usable ADB devices are connected."""


class MultipleDevicesError(GenyAdbError):
    """Multiple ADB devices are connected and no ``--device`` was given.

    Attributes:
        serials: The list of detected device serials.
    """

    def __init__(self, serials: list[str]) -> None:
        self.serials = serials
        joined = ", ".join(serials)
        super().__init__(
            f"multiple devices connected ({joined}); pass --device to disambiguate"
        )


class ConfigError(GenyAdbError):
    """A YAML profile/preset file is missing or malformed."""
