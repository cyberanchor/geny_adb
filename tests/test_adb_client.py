"""Tests for :mod:`geny_adb.core.adb` (mostly the parsing/dispatch logic)."""

from __future__ import annotations

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from geny_adb.core.adb import AdbClient
from geny_adb.core.exceptions import AdbError, DeviceNotFoundError, MultipleDevicesError


def _completed(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


# ---------------------------------------------------------------------------
# list_devices
# ---------------------------------------------------------------------------


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.subprocess.run")
def test_list_devices_parses_output(mock_run: MagicMock, _which: MagicMock) -> None:
    mock_run.return_value = _completed(
        stdout=(
            "List of devices attached\n"
            "emulator-5554\tdevice\n"
            "192.168.56.101:5555\tdevice\n"
            "ZX1G427HHH\toffline\n"
            "\n"
        ),
    )
    serials = AdbClient.list_devices()
    assert serials == ["emulator-5554", "192.168.56.101:5555"]


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.subprocess.run")
def test_list_devices_empty(mock_run: MagicMock, _which: MagicMock) -> None:
    mock_run.return_value = _completed(stdout="List of devices attached\n\n")
    assert AdbClient.list_devices() == []


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.subprocess.run")
def test_list_devices_raises_on_failure(mock_run: MagicMock, _which: MagicMock) -> None:
    mock_run.return_value = _completed(returncode=1, stderr="adb: failed")
    with pytest.raises(AdbError):
        AdbClient.list_devices()


# ---------------------------------------------------------------------------
# Constructor / auto-select
# ---------------------------------------------------------------------------


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.AdbClient.list_devices", return_value=[])
def test_constructor_no_devices(_list: MagicMock, _which: MagicMock) -> None:
    with pytest.raises(DeviceNotFoundError):
        AdbClient()


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.AdbClient.list_devices", return_value=["a", "b"])
def test_constructor_multiple_devices(_list: MagicMock, _which: MagicMock) -> None:
    with pytest.raises(MultipleDevicesError):
        AdbClient()


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.AdbClient.list_devices", return_value=["emulator-5554"])
def test_constructor_single_device_autoselects(_list: MagicMock, _which: MagicMock) -> None:
    client = AdbClient()
    assert client.serial == "emulator-5554"


# ---------------------------------------------------------------------------
# run / shell
# ---------------------------------------------------------------------------


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.subprocess.run")
def test_run_failure_raises(mock_run: MagicMock, _which: MagicMock) -> None:
    mock_run.return_value = _completed(returncode=1, stderr="boom")
    client = AdbClient("emulator-5554")
    with pytest.raises(AdbError) as excinfo:
        client.run(["shell", "echo", "ok"])
    assert "shell echo ok" in excinfo.value.cmd
    assert excinfo.value.returncode == 1
    assert "boom" in excinfo.value.stderr


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.subprocess.run")
def test_run_check_false_swallows_error(mock_run: MagicMock, _which: MagicMock) -> None:
    mock_run.return_value = _completed(returncode=1, stderr="boom")
    client = AdbClient("emulator-5554")
    result = client.run(["shell", "false"], check=False)
    assert result.returncode == 1
    assert result.stderr == "boom"


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.subprocess.run")
def test_shell_accepts_list_and_string(mock_run: MagicMock, _which: MagicMock) -> None:
    mock_run.return_value = _completed(stdout="hello\n")
    client = AdbClient("emulator-5554")

    client.shell(["echo", "hi"])
    args, _ = mock_run.call_args
    assert args[0] == ["/usr/bin/adb", "-s", "emulator-5554", "shell", "echo", "hi"]

    client.shell("getprop | head -1")
    args, _ = mock_run.call_args
    assert args[0] == ["/usr/bin/adb", "-s", "emulator-5554", "shell", "getprop | head -1"]


# ---------------------------------------------------------------------------
# getprop_all
# ---------------------------------------------------------------------------


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.subprocess.run")
def test_getprop_all_parses_brackets(mock_run: MagicMock, _which: MagicMock) -> None:
    sample = (
        "[ro.build.id]: [SP1A.210812.016.G973FXXSGHWA3]\n"
        "[ro.product.model]: [SM-G973F]\n"
        "[bluetooth.bdaddr]: []\n"
        "garbage line without brackets\n"
    )
    mock_run.return_value = _completed(stdout=sample)
    client = AdbClient("emulator-5554")
    props = client.getprop_all()
    assert props["ro.build.id"] == "SP1A.210812.016.G973FXXSGHWA3"
    assert props["ro.product.model"] == "SM-G973F"
    assert props["bluetooth.bdaddr"] == ""
    assert "garbage line without brackets" not in props


# ---------------------------------------------------------------------------
# list_packages / is_package_disabled
# ---------------------------------------------------------------------------


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.subprocess.run")
def test_list_packages_strips_prefix(mock_run: MagicMock, _which: MagicMock) -> None:
    mock_run.return_value = _completed(
        stdout="package:com.android.phone\npackage:com.android.camera2\n\n",
    )
    client = AdbClient("emulator-5554")
    pkgs = client.list_packages()
    assert pkgs == ["com.android.phone", "com.android.camera2"]


# ---------------------------------------------------------------------------
# root failure detection
# ---------------------------------------------------------------------------


@patch("geny_adb.core.adb.shutil.which", return_value="/usr/bin/adb")
@patch("geny_adb.core.adb.subprocess.run")
def test_root_detects_production_message(mock_run: MagicMock, _which: MagicMock) -> None:
    mock_run.return_value = _completed(
        returncode=0,
        stdout="adbd cannot run as root in production builds\n",
    )
    client = AdbClient("emulator-5554")
    with pytest.raises(AdbError):
        client.root()
