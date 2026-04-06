from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import time
from typing import Callable

from .core import UnsupportedEntryError, ZipEntry, ZipFormatError, extract_entries


@dataclass(frozen=True)
class ZipProcessResult:
    zip_path: Path
    extracted: list[Path]
    skipped: list[ZipEntry]
    removed_source: bool


def _list_zip_files(folder: Path, recursive: bool) -> list[Path]:
    pattern = "**/*.zip" if recursive else "*.zip"
    return sorted([p for p in folder.glob(pattern) if p.is_file()], key=lambda p: str(p).lower())


def _list_zip_files_multi(folders: list[Path], recursive: bool) -> list[Path]:
    all_paths: list[Path] = []
    for folder in folders:
        all_paths.extend(_list_zip_files(folder, recursive=recursive))
    return sorted(set(all_paths), key=lambda p: str(p).lower())


def process_zip_file(
    zip_path: Path,
    output_dir: Path,
    *,
    overwrite: bool = False,
    largest_only: bool = False,
    keep_source: bool = True,
) -> ZipProcessResult:
    extracted, skipped = extract_entries(
        zip_path,
        output_dir,
        overwrite=overwrite,
        largest_only=largest_only,
    )
    if not extracted:
        raise UnsupportedEntryError(
            f"No extractable entries in {zip_path} (supported: store, deflate; non-encrypted)."
        )

    removed_source = False
    if not keep_source:
        zip_path.unlink()
        removed_source = True

    return ZipProcessResult(
        zip_path=zip_path,
        extracted=extracted,
        skipped=skipped,
        removed_source=removed_source,
    )


def process_folder_once(
    folder: Path,
    *,
    output_dir: Path | None = None,
    recursive: bool = False,
    overwrite: bool = False,
    largest_only: bool = False,
    keep_source: bool = True,
    on_log: Callable[[str], None] | None = None,
) -> tuple[int, int]:
    sink = on_log if on_log is not None else (lambda _msg: None)
    output_dir = output_dir.resolve() if output_dir is not None else None
    folder = folder.resolve()

    success = 0
    failed = 0

    for zip_path in _list_zip_files(folder, recursive=recursive):
        try:
            target_dir = output_dir if output_dir is not None else zip_path.parent
            result = process_zip_file(
                zip_path,
                target_dir,
                overwrite=overwrite,
                largest_only=largest_only,
                keep_source=keep_source,
            )
            success += 1
            sink(f"[ok] {result.zip_path}")
            for path in result.extracted:
                sink(f"  extracted: {path}")
            if result.skipped:
                for entry in result.skipped:
                    sink(
                        f"  skipped: {entry.name} (method={entry.compression_method}, encrypted={entry.is_encrypted})"
                    )
            if result.removed_source:
                sink(f"  removed source zip: {result.zip_path}")
        except (ZipFormatError, UnsupportedEntryError, OSError, ValueError) as exc:
            failed += 1
            sink(f"[error] {zip_path}: {exc}")

    return success, failed


def watch_folder(
    folder: Path,
    *,
    output_dir: Path | None = None,
    recursive: bool = False,
    overwrite: bool = False,
    largest_only: bool = False,
    keep_source: bool = True,
    stable_seconds: float = 45.0,
    scan_interval: float = 10.0,
    error_retry_seconds: float = 300.0,
    on_log: Callable[[str], None] | None = None,
) -> None:
    watch_folders(
        [folder],
        output_dir=output_dir,
        recursive=recursive,
        overwrite=overwrite,
        largest_only=largest_only,
        keep_source=keep_source,
        stable_seconds=stable_seconds,
        scan_interval=scan_interval,
        error_retry_seconds=error_retry_seconds,
        on_log=on_log,
    )


def watch_folders(
    folders: list[Path],
    *,
    output_dir: Path | None = None,
    recursive: bool = False,
    overwrite: bool = False,
    largest_only: bool = False,
    keep_source: bool = True,
    stable_seconds: float = 45.0,
    scan_interval: float = 10.0,
    error_retry_seconds: float = 300.0,
    on_log: Callable[[str], None] | None = None,
) -> None:
    if stable_seconds < 0:
        raise ValueError("stable_seconds must be >= 0.")
    if scan_interval <= 0:
        raise ValueError("scan_interval must be > 0.")
    if error_retry_seconds <= 0:
        raise ValueError("error_retry_seconds must be > 0.")
    if not folders:
        raise ValueError("folders cannot be empty.")

    sink = on_log if on_log is not None else (lambda _msg: None)
    output_dir = output_dir.resolve() if output_dir is not None else None
    folders = [f.resolve() for f in folders]

    # path -> (size, mtime_ns, unchanged_since_monotonic)
    states: dict[Path, tuple[int, int, float]] = {}
    # path -> (size, mtime_ns), to avoid repeat processing when keep_source=True
    processed: dict[Path, tuple[int, int]] = {}
    # path -> ((size, mtime_ns), failed_at_monotonic), avoid log spam but allow retry.
    failed: dict[Path, tuple[tuple[int, int], float]] = {}

    watched = ", ".join(str(f) for f in folders)
    sink(
        f"watching: [{watched}] | output={output_dir if output_dir is not None else 'same directory as each zip'} | recursive={recursive} | stable_seconds={stable_seconds} | scan_interval={scan_interval} | error_retry_seconds={error_retry_seconds}"
    )

    while True:
        now = time.monotonic()
        zips = _list_zip_files_multi(folders, recursive=recursive)
        present = set(zips)

        for cache in (states, processed, failed):
            for path in list(cache):
                if path not in present:
                    cache.pop(path, None)

        for zip_path in zips:
            try:
                st = zip_path.stat()
            except OSError:
                continue

            size = int(st.st_size)
            mtime_ns = int(st.st_mtime_ns)
            fingerprint = (size, mtime_ns)

            prev = states.get(zip_path)
            if prev and prev[0] == size and prev[1] == mtime_ns:
                unchanged_since = prev[2]
            else:
                unchanged_since = now
            states[zip_path] = (size, mtime_ns, unchanged_since)

            if now - unchanged_since < stable_seconds:
                continue
            if processed.get(zip_path) == fingerprint:
                continue
            failed_entry = failed.get(zip_path)
            if failed_entry is not None and failed_entry[0] == fingerprint:
                failed_at = failed_entry[1]
                if now - failed_at < error_retry_seconds:
                    continue

            try:
                target_dir = output_dir if output_dir is not None else zip_path.parent
                result = process_zip_file(
                    zip_path,
                    target_dir,
                    overwrite=overwrite,
                    largest_only=largest_only,
                    keep_source=keep_source,
                )
                processed[zip_path] = fingerprint
                failed.pop(zip_path, None)

                sink(f"[ok] {result.zip_path}")
                for path in result.extracted:
                    sink(f"  extracted: {path}")
                if result.skipped:
                    for entry in result.skipped:
                        sink(
                            f"  skipped: {entry.name} (method={entry.compression_method}, encrypted={entry.is_encrypted})"
                        )
                if result.removed_source:
                    sink(f"  removed source zip: {result.zip_path}")
            except FileExistsError:
                processed[zip_path] = fingerprint
                failed.pop(zip_path, None)
                sink(f"[skip] {zip_path}: target file already exists.")
            except (ZipFormatError, UnsupportedEntryError, OSError, ValueError) as exc:
                failed[zip_path] = (fingerprint, now)
                sink(f"[error] {zip_path}: {exc}")

        time.sleep(scan_interval)
