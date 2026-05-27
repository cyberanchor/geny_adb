"""YAML configuration loader for profiles and presets.

The CLI ships built-in YAML files inside :mod:`geny_adb.profiles` and
:mod:`geny_adb.presets` but the user can always override them with a
local path on the command-line. This module hides the difference between
the two sources behind a single :func:`load_yaml` entry-point.
"""

from __future__ import annotations

import importlib.resources as resources
from pathlib import Path
from typing import Any

import yaml

from geny_adb.core.exceptions import ConfigError


def load_yaml(source: str | Path) -> dict[str, Any]:
    """Load a YAML document from a filesystem path.

    Args:
        source: Path to a ``.yaml`` / ``.yml`` file.

    Returns:
        The parsed mapping at the document root.

    Raises:
        ConfigError: When the file is missing, unreadable, contains
            invalid YAML, or whose root element is not a mapping.
    """
    path = Path(source)
    if not path.exists():
        raise ConfigError(f"config file not found: {path}")
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"YAML root in {path} must be a mapping, got {type(data).__name__}")
    return data


def load_packaged_yaml(package: str, name: str) -> dict[str, Any]:
    """Load a YAML file shipped inside the installed package.

    Args:
        package: The sub-package containing the resource, e.g.
            ``"geny_adb.profiles"`` or ``"geny_adb.presets"``.
        name: The file name relative to *package*, e.g.
            ``"samsung_s10.yaml"``.

    Returns:
        The parsed mapping at the document root.

    Raises:
        ConfigError: If the file cannot be located, parsed or has a
            non-mapping root.
    """
    try:
        text = resources.files(package).joinpath(name).read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError) as exc:
        raise ConfigError(f"bundled config not found: {package}/{name}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {package}/{name}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(
            f"YAML root in {package}/{name} must be a mapping, got {type(data).__name__}"
        )
    return data


def resolve_profile(value: str | Path) -> dict[str, Any]:
    """Resolve a ``--profile`` argument.

    When *value* exists on disk it is loaded as a regular YAML file.
    Otherwise we treat *value* as the stem of a built-in profile under
    :mod:`geny_adb.profiles` and append ``".yaml"`` automatically.

    Args:
        value: Either a path or a bare profile name (e.g. ``samsung_s10``).
    """
    path = Path(value)
    if path.exists():
        return load_yaml(path)
    return load_packaged_yaml("geny_adb.profiles", f"{value}.yaml")


def resolve_preset(value: str | Path, *, kind: str) -> dict[str, Any]:
    """Resolve a ``--preset`` argument.

    Args:
        value: Either a path or a bare preset name (e.g. ``default``).
        kind: The preset family, used to look up the built-in name when
            *value* is not a path. Must be one of
            ``"disable" | "cleanup" | "fdroid"``.
    """
    path = Path(value)
    if path.exists():
        return load_yaml(path)
    return load_packaged_yaml("geny_adb.presets", f"{kind}_{value}.yaml")
