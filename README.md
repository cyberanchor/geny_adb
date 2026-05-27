# geny-adb

> Unified, opinionated ADB toolkit for **Genymotion** emulators.

`geny-adb` consolidates the six standalone helper scripts that used to
live in this project (`adb.py`, `adb_info.py`, `apk.py`, `ff.py`,
`build.prop_mod.py`, `id_cleanup.py`) into a single, well-tested Python
package with a uniform CLI, YAML-driven configuration and a modern
F-Droid client.

```
geny-adb info     # device discovery → text / HTML / JSON report
geny-adb disable  # disable system packages via pm disable-user
geny-adb enable   # re-enable previously disabled packages
geny-adb cleanup  # wipe android_id / advertising_id / accounts
geny-adb apk      # F-Droid installer (index-v2.json)
geny-adb prop     # apply / dump / diff build.prop fingerprints
```

## Features

* **Single CLI** powered by [Click](https://click.palletsprojects.com/)
  with rich, copy-pasteable `--help` for every verb.
* **Modern F-Droid backend** — reads `index-v2.json` instead of the
  deprecated XML index.
* **Profile-driven `build.prop` patcher** — fingerprints live in YAML
  (`profiles/samsung_s10.yaml`, `pixel_8.yaml`, `oneplus_11.yaml`,
  `xiaomi_13.yaml`); add new ones without touching code.
* **Comment-preserving build.prop edits** — original line order and
  comments are kept; new keys go into a clearly labelled block.
* **Bulk `getprop`** in a single ADB invocation (used to be ~30 round-trips).
* **Per-device, structured logging** with rich console formatting and
  optional file capture. Six levels: `TRACE` (5) / `DEBUG` (10) / `INFO`
  (20) / `WARNING` (30) / `ERROR` (40) / `CRITICAL` (50). Activate the
  full firehose with `--trace`.
* **Dry-run** flag on every destructive command.
* **pytest test-suite** with subprocess mocking; no real device needed.

## Requirements

* Python 3.10+
* `adb` on `$PATH` (Android SDK Platform Tools)
* For `prop apply` / `cleanup`: a Genymotion emulator with `adb root`
  and `adb remount` available (the default for Genymotion personal
  edition images)

## Installation

```bash
# clone & install in editable mode
git clone <this-repo>
cd geny_adb
pip install -e ".[dev]"

# or as a regular package
pip install .
```

After installation the `geny-adb` console script is on `$PATH` and the
package can also be invoked as `python -m geny_adb`.

## Quick examples

```bash
# List connected devices
geny-adb devices

# Full HTML report
geny-adb info --format html -o report.html

# Just the device identifiers section, JSON
geny-adb info --format json --sections identifiers

# Dry-run the default disable preset (no changes made)
geny-adb disable --preset default --dry-run

# Reset identifiers and reboot
geny-adb cleanup --preset default --reboot

# Install the curated F-Droid bundle on emulator-5554
geny-adb -d emulator-5554 apk install --preset default

# Show what samsung_s10 would change in the current build.prop set
geny-adb prop diff --profile samsung_s10

# Apply the Samsung S10 fingerprint and reboot
geny-adb prop apply --profile samsung_s10 --reboot
```

## Logging

```
--quiet     console=WARNING
(default)   console=INFO
--verbose   console=DEBUG
--trace     console=TRACE      # every adb command + parser step
--log-file <path>              # always TRACE in the file
```

The file handler always logs at `TRACE`, regardless of the console
level — `geny-adb --log-file run.log apply ...` records everything
needed to reproduce a session.

## CLI map

| Command                   | Legacy script              | Notes                                  |
|---------------------------|----------------------------|----------------------------------------|
| `geny-adb info`           | `adb_info.py`              | Single `getprop`, external Jinja template, JSON output. |
| `geny-adb disable`/`enable` | `adb.py` / `disable_pkg.py` | Verifies state via `pm list packages -d`. |
| `geny-adb cleanup`        | `id_cleanup.py` / `.sh`    | YAML preset, optional auto-reboot.     |
| `geny-adb apk install`    | `apk.py`                   | F-Droid v2 index, hash-verified.       |
| `geny-adb prop apply`     | `ff.py` / `build.prop_mod.py` | YAML profile, preserves comments.     |
| `geny-adb prop dump`      | —                          | Mirrors all build.prop files locally.  |
| `geny-adb prop diff`      | —                          | Profile vs current device.             |

## YAML configuration

### Profiles

Drop a new file under `geny_adb/profiles/` (or anywhere on disk and
point `--profile` at it). Profile schema:

```yaml
name: "Samsung Galaxy S10 (SM-G973F)"
description: "Genymotion fingerprint profile."
paths:                          # build.prop files to touch
  - /system/build.prop
  - /system/vendor/build.prop
  # ...
common:                         # applied to every file
  ro.product.model: "SM-G973F"
  ro.build.fingerprint: "samsung/.../G973FXXSGHWA3:user/release-keys"
per_file:                       # path-specific overrides
  /system/vendor/build.prop:
    ro.product.vendor.model: "SM-G973F"
```

### Presets

```yaml
# disable_default.yaml
packages:
  - com.android.camera2
  - com.amaze.filemanager
```

The CLI looks for built-in presets under `geny_adb/presets/` named
`disable_<n>.yaml`, `cleanup_<n>.yaml`, `fdroid_<n>.yaml` so the user
can just write `--preset default`.

## Development

```bash
pip install -e ".[dev]"
pytest             # run the test-suite
ruff check .       # lint
mypy geny_adb      # type-check
```

## Safety

`geny-adb` is built for **Genymotion** images where `adb root` and
`adb remount` always succeed. Running `prop apply` or `cleanup` against
a real handset will fail loudly (`adbd cannot run as root in production`
or remount EACCES) — the toolkit does not attempt to bypass these
protections.
