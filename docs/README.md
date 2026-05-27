# geny-adb documentation

Auxiliary documentation that complements the top-level `README.md`.

## Contents

- [`reference/`](reference/) — original reference materials (real Samsung S10
  `build.prop` dumps, annotated notes, Telegram permissions) that were used
  to design the YAML fingerprint profile.

## Quick links

- Top-level usage: see [`../README.md`](../README.md).
- CLI commands reference: run `geny-adb --help` and `geny-adb <subcommand> --help`.
- YAML profile schema: see comments at the top of any file in `geny_adb/profiles/`.
- Built-in presets: see comments at the top of any file in `geny_adb/presets/`.

## Adding a new device profile

1. Pull `build.prop` from the target device (`adb pull /system/build.prop`).
2. Copy `geny_adb/profiles/samsung_s10.yaml` as a template.
3. Replace `common.ro.product.*`, `common.ro.build.*`, and the
   per-partition overrides under `per_file`.
4. Smoke-test with:
   ```bash
   geny-adb prop apply --profile /path/to/new_profile.yaml --dry-run
   ```
5. If everything looks right, drop the YAML into `geny_adb/profiles/`
   and refer to it by basename (e.g. `--profile new_profile`).

## Logging cheat-sheet

| Flag             | Console level | File level (when `--log-file` set) |
|------------------|---------------|-------------------------------------|
| (default)        | INFO          | TRACE                               |
| `--verbose`      | DEBUG         | TRACE                               |
| `--trace`        | TRACE         | TRACE                               |
| `--quiet`        | WARNING       | TRACE                               |

`TRACE` (numeric value `5`, below `DEBUG`) is a custom level introduced
for deep instrumentation; it dumps every ADB invocation, parsing step
and intermediate value. Use it when debugging or shipping bug reports.
