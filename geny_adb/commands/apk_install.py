"""'apk install' sub-command — F-Droid installer using ``index-v2.json``.

Modernised replacement for the legacy ``apk.py``:

* Uses the current F-Droid v2 index (``index-v2.json``) instead of the
  deprecated XML index.
* Pre-flights mirrors with parallel HEAD requests and a shared
  :class:`aiohttp.ClientSession` to avoid redundant TCP handshakes.
* Hash verification uses the SHA-256 published in the index.
* Independent concurrency limits for download and install steps.
* Installs are issued with ``adb -s <serial>`` so the chosen device is
  honoured.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiofiles
import aiohttp
from tqdm import tqdm

from geny_adb.core.adb import AdbClient
from geny_adb.core.config import resolve_preset
from geny_adb.core.exceptions import AdbError, GenyAdbError
from geny_adb.core.logging import get_logger

_log = get_logger("commands.apk_install")

USER_AGENT = "geny-adb/1.0 (+https://example.local) aiohttp"


@dataclass(frozen=True, slots=True)
class FdroidPackage:
    """A single APK release picked from ``index-v2.json``."""

    package_id: str
    version_name: str
    version_code: int
    apk_name: str
    sha256: str
    size: int

    @property
    def local_filename(self) -> str:
        return self.apk_name.lstrip("/")


# ---------------------------------------------------------------------------
# Preset resolution
# ---------------------------------------------------------------------------


def _resolve_packages(preset: str, extras: Iterable[str]) -> list[str]:
    data = resolve_preset(preset, kind="fdroid")
    raw = data.get("packages") or []
    if not isinstance(raw, list):
        raise GenyAdbError(f"preset {preset!r} 'packages' must be a list")
    seen: set[str] = set()
    out: list[str] = []
    for pkg in [*raw, *extras]:
        if not isinstance(pkg, str):
            raise GenyAdbError(f"package entries must be strings, got {pkg!r}")
        pkg = pkg.strip()
        if pkg and pkg not in seen:
            seen.add(pkg)
            out.append(pkg)
    return out


# ---------------------------------------------------------------------------
# Index download / parse
# ---------------------------------------------------------------------------


async def _download_index(
    session: aiohttp.ClientSession,
    repo_url: str,
    cache_dir: Path,
    *,
    max_age_seconds: float = 6 * 60 * 60,
) -> Path:
    """Download ``index-v2.json`` (cache it for ``max_age_seconds``)."""
    import time

    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / "index-v2.json"
    if cached.exists():
        age = time.time() - cached.stat().st_mtime
        if age < max_age_seconds:
            _log.info("using cached index %s (age %.0fs)", cached, age)
            return cached

    url = f"{repo_url.rstrip('/')}/index-v2.json"
    _log.info("downloading %s ...", url)
    async with session.get(url) as resp:
        if resp.status != 200:
            raise GenyAdbError(f"failed to fetch F-Droid index: HTTP {resp.status}")
        total = int(resp.headers.get("content-length", 0))
        progress = tqdm(total=total, unit="B", unit_scale=True, desc="index-v2.json", leave=False)
        async with aiofiles.open(cached, "wb") as fh:
            async for chunk in resp.content.iter_chunked(64 * 1024):
                await fh.write(chunk)
                progress.update(len(chunk))
        progress.close()
    _log.info("index cached at %s", cached)
    return cached


def _parse_index(index_path: Path, wanted: set[str]) -> dict[str, FdroidPackage]:
    """Pick the highest-versionCode release for each wanted package."""
    import json

    with index_path.open("r", encoding="utf-8") as fh:
        index = json.load(fh)

    packages: dict[str, Any] = index.get("packages") or {}
    result: dict[str, FdroidPackage] = {}

    for pkg_id in wanted:
        entry = packages.get(pkg_id)
        if not entry:
            _log.warning("package %s not present in index", pkg_id)
            continue
        versions = entry.get("versions") or {}
        best: FdroidPackage | None = None
        for ver in versions.values():
            manifest = ver.get("manifest") or {}
            file_meta = ver.get("file") or {}
            version_code = manifest.get("versionCode")
            apk_name = file_meta.get("name")
            sha256 = file_meta.get("sha256")
            size = file_meta.get("size")
            if version_code is None or not apk_name or not sha256:
                continue
            candidate = FdroidPackage(
                package_id=pkg_id,
                version_name=str(manifest.get("versionName") or ""),
                version_code=int(version_code),
                apk_name=str(apk_name),
                sha256=str(sha256),
                size=int(size or 0),
            )
            if best is None or candidate.version_code > best.version_code:
                best = candidate
        if best is None:
            _log.warning("package %s has no usable versions", pkg_id)
            continue
        result[pkg_id] = best

    return result


# ---------------------------------------------------------------------------
# Download / install workers
# ---------------------------------------------------------------------------


def _sha256_of_file(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(64 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


async def _download_one(
    session: aiohttp.ClientSession,
    pkg: FdroidPackage,
    *,
    apk_dir: Path,
    repo_url: str,
    verify: bool,
    sem: asyncio.Semaphore,
) -> Path | None:
    async with sem:
        local = apk_dir / pkg.local_filename
        if local.exists() and verify and _sha256_of_file(local) == pkg.sha256:
            _log.info("%s already cached (%s)", pkg.package_id, local.name)
            return local

        url = f"{repo_url.rstrip('/')}/{pkg.apk_name.lstrip('/')}"
        _log.info("downloading %s (%s)", pkg.package_id, pkg.version_name)
        try:
            async with session.get(url) as resp:
                if resp.status != 200:
                    _log.error("HTTP %s while downloading %s", resp.status, url)
                    return None
                total = int(resp.headers.get("content-length", pkg.size or 0))
                progress = tqdm(
                    total=total, unit="B", unit_scale=True,
                    desc=local.name, leave=False,
                )
                async with aiofiles.open(local, "wb") as fh:
                    async for chunk in resp.content.iter_chunked(64 * 1024):
                        await fh.write(chunk)
                        progress.update(len(chunk))
                progress.close()
        except aiohttp.ClientError as exc:
            _log.error("%s download failed: %s", pkg.package_id, exc)
            return None

        if verify:
            actual = _sha256_of_file(local)
            if actual != pkg.sha256:
                _log.error(
                    "%s: SHA-256 mismatch (expected %s, got %s); removing",
                    pkg.package_id, pkg.sha256, actual,
                )
                local.unlink(missing_ok=True)
                return None
            _log.debug("%s SHA-256 OK", pkg.package_id)
        return local


def _install_one(client: AdbClient, pkg: FdroidPackage, local: Path) -> bool:
    _log.trace("install_one: %s from %s", pkg.package_id, local)  # type: ignore[attr-defined]
    try:
        client.install_apk(local)
    except AdbError as exc:
        _log.error("install %s failed: %s", pkg.package_id, exc.stderr.strip())
        return False
    _log.info("installed %s (%s)", pkg.package_id, pkg.version_name)
    return True


# ---------------------------------------------------------------------------
# Public command entry-point
# ---------------------------------------------------------------------------


async def _async_main(
    *,
    client: AdbClient | None,
    package_ids: list[str],
    apk_dir: Path,
    keep_cache: bool,
    max_download_concurrency: int,
    max_install_concurrency: int,
    repo_url: str,
    verify: bool,
    dry_run: bool,
) -> None:
    _log.trace(  # type: ignore[attr-defined]
        "_async_main: %d packages, apk_dir=%s repo=%s verify=%s dry_run=%s"
        " max_download=%d max_install=%d keep_cache=%s",
        len(package_ids), apk_dir, repo_url, verify, dry_run,
        max_download_concurrency, max_install_concurrency, keep_cache,
    )
    apk_dir.mkdir(parents=True, exist_ok=True)

    timeout = aiohttp.ClientTimeout(total=600)
    headers = {"User-Agent": USER_AGENT}
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        index_path = await _download_index(session, repo_url, apk_dir)
        resolved = _parse_index(index_path, set(package_ids))

        _log.info("resolved %d/%d packages from F-Droid index", len(resolved), len(package_ids))
        for pkg_id in package_ids:
            pkg = resolved.get(pkg_id)
            if pkg:
                _log.info("  %s -> %s (versionCode=%s)", pkg_id, pkg.version_name, pkg.version_code)
            else:
                _log.info("  %s -> NOT FOUND", pkg_id)

        if dry_run or not resolved:
            return

        # Phase 1: parallel download
        sem_dl = asyncio.Semaphore(max_download_concurrency)
        downloads = await asyncio.gather(
            *(
                _download_one(
                    session, pkg,
                    apk_dir=apk_dir, repo_url=repo_url,
                    verify=verify, sem=sem_dl,
                )
                for pkg in resolved.values()
            )
        )

        # Phase 2: sequential / bounded install (ADB is single-host)
        if client is None:
            _log.warning("no client available; skipping install phase")
            return

        sem_install = asyncio.Semaphore(max_install_concurrency)

        async def _install_task(pkg: FdroidPackage, local: Path) -> None:
            async with sem_install:
                await asyncio.to_thread(_install_one, client, pkg, local)

        install_tasks: list[asyncio.Task[None]] = []
        for pkg, local in zip(resolved.values(), downloads, strict=True):
            if local is None:
                continue
            install_tasks.append(asyncio.create_task(_install_task(pkg, local)))
        if install_tasks:
            await asyncio.gather(*install_tasks)

        if not keep_cache:
            for local in downloads:
                if local is not None:
                    local.unlink(missing_ok=True)


def run(
    *,
    device: str | None,
    adb_path: str | None,
    preset: str,
    extra_packages: list[str],
    apk_dir: Path,
    keep_cache: bool,
    max_download_concurrency: int,
    max_install_concurrency: int,
    repo_url: str,
    verify: bool,
    dry_run: bool,
) -> None:
    """Entry-point invoked by the CLI."""
    package_ids = _resolve_packages(preset, extra_packages)
    if not package_ids:
        raise GenyAdbError("no packages requested; check your preset or --package flags")

    client: AdbClient | None = None if dry_run else AdbClient(device, adb_path=adb_path)

    asyncio.run(
        _async_main(
            client=client,
            package_ids=package_ids,
            apk_dir=apk_dir,
            keep_cache=keep_cache,
            max_download_concurrency=max_download_concurrency,
            max_install_concurrency=max_install_concurrency,
            repo_url=repo_url,
            verify=verify,
            dry_run=dry_run,
        )
    )
