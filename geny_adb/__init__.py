"""geny-adb: unified ADB toolkit for Genymotion emulators.

A single command-line interface that consolidates the device-management
helpers previously scattered across several Python scripts (``adb.py``,
``adb_info.py``, ``apk.py``, ``ff.py``, ``build.prop_mod.py``,
``id_cleanup.py``).

The toolkit targets Genymotion x86/x86_64 emulators where ``adb root``
and ``adb remount`` are always available; it is **not** intended for
production hardware.

Public sub-modules
------------------
* :mod:`geny_adb.core` – shared infrastructure (ADB client, logging,
  configuration loader, exceptions).
* :mod:`geny_adb.commands` – one module per CLI verb.
* :mod:`geny_adb.cli` – the :mod:`click`-based entry-point.

Run ``geny-adb --help`` (or ``python -m geny_adb --help``) for the full
list of commands and flags.
"""

from __future__ import annotations

__all__ = ["__version__"]
__version__ = "1.0.0"
