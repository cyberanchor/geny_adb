# Reference materials

This directory contains the original reference inputs that informed the
design of `geny-adb`. They are NOT shipped with the installed package
(see `pyproject.toml`) — they exist here purely for documentation and
auditability.

| File | Description |
|------|-------------|
| `build.prop.md`, `build.prop1.md`, `build.prop2.md`, `build.prop3.md` | Annotated reference notes describing the meaning of common `build.prop` keys across partitions. |
| `build.prop.s10_sample.txt` | Raw `build.prop` extract from a real Samsung Galaxy S10 (SM-G973F). |
| `build.prop_.s10_sample.txt` | Companion `build.prop_` extract from the same device. |
| `s10_info.txt` | Verbose device sheet for the Samsung S10 — full property list used to cross-check the YAML profile. |
| `tg_permissions.txt` | Telegram Android permission manifest snapshot (useful when validating telephony fingerprinting). |

## How these map to the codebase

- The YAML fingerprint profile at
  `geny_adb/profiles/samsung_s10.yaml` was hand-derived from
  `build.prop.s10_sample.txt`, `build.prop_.s10_sample.txt` and
  `s10_info.txt`. Whenever the upstream device build is bumped, the
  reference files here should be refreshed first, then the YAML profile
  re-generated.
- The `build.prop*.md` notes inform which keys are touched per-partition
  in `_load_profile()` (see `geny_adb/commands/build_prop.py`).
- `tg_permissions.txt` is not consumed programmatically; it is kept so
  future telephony / SIM-mimicking work can reuse it.

## Reproducing the reference dumps

On a rooted Samsung S10 (Android 12 stock) the dumps were produced via:

```bash
adb shell su -c 'cat /system/build.prop'   > build.prop.s10_sample.txt
adb shell su -c 'getprop'                  > s10_info.txt
```

For Telegram permissions:

```bash
adb shell dumpsys package org.telegram.messenger | grep -E 'permission|granted' > tg_permissions.txt
```
