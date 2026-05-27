"""'info' sub-command — device discovery and report generation.

Replaces the legacy 736-line ``adb_info.py``. Major improvements:

* ``getprop`` is called **once** instead of ~30 times.
* Pipelines like ``dumpsys ... | grep mImei`` are evaluated on the
  *device* (via ``adb shell sh -c '...'``) rather than on the host.
* Every section is independently toggleable from the CLI.
* The HTML report uses an external Jinja template (no more embedded
  300-line strings).
* Reports can be emitted as ``text``, ``html`` or ``json``.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from geny_adb.core.adb import AdbClient
from geny_adb.core.exceptions import AdbError
from geny_adb.core.logging import get_logger

_log = get_logger("commands.info")


SectionRenderer = Callable[[AdbClient, dict[str, str]], Any]


def _safe(call: Callable[[], str]) -> str:
    """Run *call* and convert any ADB error into the string ``"N/A"``."""
    try:
        return call().strip() or "N/A"
    except AdbError as exc:
        _log.debug("section call failed: %s", exc.stderr.strip() or exc.stdout.strip())
        return "N/A"


# ---------------------------------------------------------------------------
# Section implementations
# ---------------------------------------------------------------------------


def _section_overview(client: AdbClient, props: dict[str, str]) -> dict[str, str]:
    return {
        "Serial": client.serial,
        "Manufacturer": props.get("ro.product.manufacturer", "N/A"),
        "Brand": props.get("ro.product.brand", "N/A"),
        "Model": props.get("ro.product.model", "N/A"),
        "Device": props.get("ro.product.device", "N/A"),
        "Android version": props.get("ro.build.version.release", "N/A"),
        "SDK": props.get("ro.build.version.sdk", "N/A"),
        "Build fingerprint": props.get("ro.build.fingerprint", "N/A"),
        "Build ID": props.get("ro.build.id", "N/A"),
        "Build tags": props.get("ro.build.tags", "N/A"),
        "Build type": props.get("ro.build.type", "N/A"),
    }


def _section_identifiers(client: AdbClient, props: dict[str, str]) -> dict[str, str]:
    android_id = _safe(lambda: client.shell(["settings", "get", "secure", "android_id"]))
    serialno = props.get("ro.serialno", "N/A")

    # Evaluate the dumpsys|grep pipeline on the *device* so the pipe works.
    imei = _safe(lambda: client.shell("dumpsys telephony.registry | grep -E 'mImei|mServiceState' | head -1"))
    if imei != "N/A" and "=" in imei:
        imei = imei.split("=", 1)[1].strip()

    wifi_iface = props.get("wifi.interface", "").strip()
    if wifi_iface:
        mac_wifi = _safe(lambda: client.shell(["cat", f"/sys/class/net/{wifi_iface}/address"]))
        mac_wifi = mac_wifi.upper()
    else:
        mac_wifi = "N/A"

    mac_bt = props.get("bluetooth.bdaddr", "") or props.get("bluetooth.address", "")
    mac_bt = mac_bt.upper() if mac_bt else "N/A"

    return {
        "Android ID": android_id,
        "Serial number": serialno,
        "IMEI": imei,
        "WiFi MAC": mac_wifi,
        "Bluetooth MAC": mac_bt,
    }


def _section_hardware(client: AdbClient, props: dict[str, str]) -> dict[str, str]:
    return {
        "CPU ABI": props.get("ro.product.cpu.abi", "N/A"),
        "CPU ABI list": props.get("ro.product.cpu.abilist", "N/A"),
        "Board": props.get("ro.product.board", "N/A"),
        "Hardware": props.get("ro.hardware", "N/A"),
        "Bootloader": props.get("ro.bootloader", "N/A"),
        "Radio version": props.get("gsm.version.baseband", "N/A"),
        "Memory (cat /proc/meminfo)": _safe(lambda: client.shell(["head", "-3", "/proc/meminfo"])),
        "CPU (cat /proc/cpuinfo)": _safe(lambda: client.shell("head -20 /proc/cpuinfo")),
    }


def _section_screen(client: AdbClient, props: dict[str, str]) -> dict[str, str]:
    return {
        "wm size": _safe(lambda: client.shell(["wm", "size"])),
        "wm density": _safe(lambda: client.shell(["wm", "density"])),
    }


def _section_storage(client: AdbClient, props: dict[str, str]) -> str:
    return _safe(lambda: client.shell(["df", "-h"]))


def _section_battery(client: AdbClient, props: dict[str, str]) -> str:
    return _safe(lambda: client.shell(["dumpsys", "battery"]))


def _section_network(client: AdbClient, props: dict[str, str]) -> str:
    return _safe(lambda: client.shell(["ip", "addr", "show"]))


def _section_packages(client: AdbClient, props: dict[str, str]) -> list[str]:
    try:
        return sorted(client.list_packages())
    except AdbError:
        return []


def _section_services(client: AdbClient, props: dict[str, str]) -> str:
    return _safe(lambda: client.shell(["service", "list"]))


def _section_processes(client: AdbClient, props: dict[str, str]) -> str:
    return _safe(lambda: client.shell(["ps", "-A"]))


def _section_sensors(client: AdbClient, props: dict[str, str]) -> str:
    return _safe(lambda: client.shell(["dumpsys", "sensorservice"]))


def _section_all_props(client: AdbClient, props: dict[str, str]) -> dict[str, str]:
    return dict(sorted(props.items()))


SECTIONS: dict[str, SectionRenderer] = {
    "overview": _section_overview,
    "identifiers": _section_identifiers,
    "hardware": _section_hardware,
    "screen": _section_screen,
    "storage": _section_storage,
    "battery": _section_battery,
    "network": _section_network,
    "packages": _section_packages,
    "services": _section_services,
    "processes": _section_processes,
    "sensors": _section_sensors,
    "all_props": _section_all_props,
}

AVAILABLE_SECTIONS: list[str] = list(SECTIONS.keys())


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------


def _render_text(report: dict[str, Any]) -> str:
    lines: list[str] = []
    for section, payload in report["sections"].items():
        lines.append(section.upper())
        lines.append("=" * len(section))
        if isinstance(payload, dict):
            width = max((len(k) for k in payload), default=0)
            for k, v in payload.items():
                v_str = str(v)
                if "\n" in v_str:
                    lines.append(f"{k}:")
                    for sub in v_str.splitlines():
                        lines.append(f"    {sub}")
                else:
                    lines.append(f"{k:<{width}} : {v_str}")
        elif isinstance(payload, list):
            for item in payload:
                lines.append(f"  - {item}")
        else:
            for sub in str(payload).splitlines():
                lines.append(sub)
        lines.append("")
    return "\n".join(lines)


def _render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False, sort_keys=False)


_TEMPLATE_DIR: Path = Path(__file__).resolve().parent.parent / "templates"


def _render_html(report: dict[str, Any]) -> str:
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "j2", "xml"]),
        keep_trailing_newline=True,
    )
    template = env.get_template("report.html.j2")
    return template.render(report=report)


# ---------------------------------------------------------------------------
# Entry-point
# ---------------------------------------------------------------------------


def run(
    *,
    device: str | None,
    adb_path: str | None,
    fmt: str,
    output: Path | None,
    sections: list[str] | None,
) -> None:
    """Collect the requested sections and emit a report.

    Args:
        device: Device serial (auto-select when ``None``).
        adb_path: Optional ADB binary override.
        fmt: ``"text" | "html" | "json"``.
        output: Optional file destination (otherwise stdout).
        sections: Limit to these section names. ``None`` means all.
    """
    _log.trace(  # type: ignore[attr-defined]
        "info.run: device=%s fmt=%s output=%s sections=%s",
        device, fmt, output, sections,
    )
    client = AdbClient(device, adb_path=adb_path)

    requested = sections or AVAILABLE_SECTIONS
    unknown = sorted(set(requested) - set(AVAILABLE_SECTIONS))
    if unknown:
        raise SystemExit(
            f"unknown section(s): {', '.join(unknown)}. "
            f"Run 'geny-adb info --list-sections' for the full list."
        )
    _log.trace("requested sections: %s", requested)  # type: ignore[attr-defined]

    _log.info("collecting device info from %s ...", client.serial)
    props = client.getprop_all()
    _log.debug("getprop returned %d keys", len(props))

    sections_data: dict[str, Any] = {}
    for name in requested:
        _log.info("  - section: %s", name)
        _log.trace("running renderer %s", name)  # type: ignore[attr-defined]
        sections_data[name] = SECTIONS[name](client, props)
        _log.trace("renderer %s returned %r", name, type(sections_data[name]).__name__)  # type: ignore[attr-defined]

    report: dict[str, Any] = {
        "device": client.serial,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "sections": sections_data,
    }

    if fmt == "json":
        text = _render_json(report)
    elif fmt == "html":
        text = _render_html(report)
    else:
        text = _render_text(report)

    if output is None:
        print(text)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
        _log.info("report written to %s", output)
