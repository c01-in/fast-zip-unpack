from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .core import (
    UnsupportedEntryError,
    ZipFormatError,
    inspect_zip,
    unwrap_single_file,
)
from .folder import process_folder_once, process_zip_file, watch_folders


METHOD_NAMES = {
    0: "store",
    8: "deflate",
}


def _format_size(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)
    unit = units[0]
    for unit in units:
        if value < 1024 or unit == units[-1]:
            break
        value /= 1024
    return f"{value:.2f}{unit}"


def cmd_inspect(args: argparse.Namespace) -> int:
    zip_path = Path(args.zip_path)
    entries = inspect_zip(zip_path)
    print(f"ZIP: {zip_path}")
    print(f"Entries: {len(entries)}")
    for idx, entry in enumerate(entries, start=1):
        method = METHOD_NAMES.get(entry.compression_method, str(entry.compression_method))
        quick = "yes" if entry.quick_extractable else "no"
        print(
            f"[{idx}] {entry.name} | method={method} | size={_format_size(entry.uncompressed_size)} | quick={quick} | mode={entry.extraction_mode}"
        )
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    zip_path = Path(args.zip_path)
    output_dir = Path(args.output_dir).resolve()
    result = process_zip_file(
        zip_path,
        output_dir,
        overwrite=args.overwrite,
        largest_only=args.largest_only,
        keep_source=not args.delete_source,
    )

    for path in result.extracted:
        print(f"extracted: {path}")

    if result.skipped:
        print("\nskipped entries (not extractable):")
        for entry in result.skipped:
            method = METHOD_NAMES.get(entry.compression_method, str(entry.compression_method))
            print(f"- {entry.name} (method={method}, encrypted={entry.is_encrypted})")

    if result.removed_source:
        print(f"removed source zip: {zip_path}")

    return 0


def cmd_unwrap(args: argparse.Namespace) -> int:
    zip_path = Path(args.zip_path)
    output_file = Path(args.output_file).resolve() if args.output_file else None
    output = unwrap_single_file(
        zip_path,
        output_file=output_file,
        overwrite=args.overwrite,
    )
    print(f"created: {output}")

    if args.delete_source:
        zip_path.unlink()
        print(f"removed source zip: {zip_path}")

    return 0


def cmd_folder(args: argparse.Namespace) -> int:
    folder = Path(args.folder)
    output_dir = Path(args.output_dir).resolve() if args.output_dir else None
    ok, failed = process_folder_once(
        folder,
        output_dir=output_dir,
        recursive=args.recursive,
        overwrite=args.overwrite,
        largest_only=args.largest_only,
        keep_source=not args.delete_source,
        on_log=print,
    )
    print(f"summary: success={ok}, failed={failed}")
    return 0 if failed == 0 else 5


def cmd_watch(args: argparse.Namespace) -> int:
    folders = [Path(p) for p in args.folders]
    output_dir = Path(args.output_dir).resolve() if args.output_dir else None
    try:
        watch_folders(
            folders,
            output_dir=output_dir,
            recursive=args.recursive,
            overwrite=args.overwrite,
            largest_only=args.largest_only,
            keep_source=not args.delete_source,
            stable_seconds=args.stable_seconds,
            scan_interval=args.scan_interval,
            error_retry_seconds=args.error_retry_seconds,
            on_log=print,
        )
    except KeyboardInterrupt:
        print("stopped by user")
        return 130
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fzu",
        description="Fast ZIP unpack tool for large media ZIP files (store + deflate).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect ZIP entries and quick-extract eligibility.")
    p_inspect.add_argument("zip_path", help="Path to ZIP file.")
    p_inspect.set_defaults(handler=cmd_inspect)

    p_extract = sub.add_parser("extract", help="Extract supported entries (store + deflate).")
    p_extract.add_argument("zip_path", help="Path to ZIP file.")
    p_extract.add_argument("-o", "--output-dir", default=".", help="Output directory.")
    p_extract.add_argument(
        "--largest-only",
        action="store_true",
        help="Extract only the largest extractable entry.",
    )
    p_extract.add_argument("--overwrite", action="store_true", help="Overwrite existing files.")
    p_extract.add_argument(
        "--delete-source",
        action="store_true",
        help="Delete source ZIP after extraction. Default is keep source ZIP.",
    )
    p_extract.set_defaults(handler=cmd_extract)

    p_unwrap = sub.add_parser(
        "unwrap",
        help="When ZIP has exactly one extractable file, output it directly.",
    )
    p_unwrap.add_argument("zip_path", help="Path to ZIP file.")
    p_unwrap.add_argument(
        "-o",
        "--output-file",
        default=None,
        help="Output file path. Default: same dir as ZIP with inner filename.",
    )
    p_unwrap.add_argument("--overwrite", action="store_true", help="Overwrite existing files.")
    p_unwrap.add_argument(
        "--delete-source",
        action="store_true",
        help="Delete source ZIP after extraction. Default is keep source ZIP.",
    )
    p_unwrap.set_defaults(handler=cmd_unwrap)

    p_folder = sub.add_parser(
        "folder",
        help="Process all ZIP files in a folder once.",
    )
    p_folder.add_argument("folder", help="Folder that contains ZIP files.")
    p_folder.add_argument(
        "-o",
        "--output-dir",
        default=None,
        help="Output directory. Default: unzip to the same directory as each ZIP.",
    )
    p_folder.add_argument("--recursive", action="store_true", help="Scan subfolders recursively.")
    p_folder.add_argument(
        "--largest-only",
        action="store_true",
        help="Extract only the largest extractable entry in each ZIP.",
    )
    p_folder.add_argument("--overwrite", action="store_true", help="Overwrite existing files.")
    p_folder.add_argument(
        "--delete-source",
        action="store_true",
        help="Delete source ZIP after extraction. Default is keep source ZIP.",
    )
    p_folder.set_defaults(handler=cmd_folder)

    p_watch = sub.add_parser(
        "watch",
        help="Watch one or more folders and auto-extract stable ZIP files.",
    )
    p_watch.add_argument("folders", nargs="+", help="One or more folders to watch.")
    p_watch.add_argument(
        "-o",
        "--output-dir",
        default=None,
        help="Output directory. Default: unzip to the same directory as each ZIP.",
    )
    p_watch.add_argument("--recursive", action="store_true", help="Watch subfolders recursively.")
    p_watch.add_argument(
        "--largest-only",
        action="store_true",
        help="Extract only the largest extractable entry in each ZIP.",
    )
    p_watch.add_argument("--overwrite", action="store_true", help="Overwrite existing files.")
    p_watch.add_argument(
        "--delete-source",
        action="store_true",
        help="Delete source ZIP after extraction. Default is keep source ZIP.",
    )
    p_watch.add_argument(
        "--stable-seconds",
        type=float,
        default=45.0,
        help="Require unchanged size/mtime for this long before processing.",
    )
    p_watch.add_argument(
        "--scan-interval",
        type=float,
        default=10.0,
        help="Folder scan interval in seconds.",
    )
    p_watch.add_argument(
        "--error-retry-seconds",
        type=float,
        default=300.0,
        help="Retry delay for unchanged failed ZIP fingerprint.",
    )
    p_watch.set_defaults(handler=cmd_watch)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (ZipFormatError, UnsupportedEntryError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
