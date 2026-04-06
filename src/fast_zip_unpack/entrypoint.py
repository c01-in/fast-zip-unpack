from __future__ import annotations

import os
import sys

from .cli import main as cli_main


SUBCOMMANDS = {"inspect", "extract", "unwrap", "folder", "watch"}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "y", "on"}:
        return True
    if value in {"0", "false", "no", "n", "off"}:
        return False
    return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_folders(default: list[str]) -> list[str]:
    raw = os.getenv("FZU_WATCH_FOLDERS")
    if raw is None or not raw.strip():
        return default
    text = raw.replace(";", ",")
    parts = [p.strip() for p in text.split(",")]
    folders = [p for p in parts if p]
    return folders or default


def build_default_watch_argv() -> list[str]:
    folders = _env_folders(["/data"])
    argv = ["watch", *folders]

    output_dir = os.getenv("FZU_OUTPUT_DIR", "").strip()
    if output_dir:
        argv.extend(["-o", output_dir])

    if _env_bool("FZU_RECURSIVE", True):
        argv.append("--recursive")
    if _env_bool("FZU_LARGEST_ONLY", False):
        argv.append("--largest-only")
    if _env_bool("FZU_OVERWRITE", False):
        argv.append("--overwrite")
    if _env_bool("FZU_DELETE_SOURCE", False):
        argv.append("--delete-source")

    stable = _env_float("FZU_STABLE_SECONDS", 45.0)
    scan = _env_float("FZU_SCAN_INTERVAL", 10.0)
    error_retry = _env_float("FZU_ERROR_RETRY_SECONDS", 300.0)
    argv.extend(
        [
            "--stable-seconds",
            str(stable),
            "--scan-interval",
            str(scan),
            "--error-retry-seconds",
            str(error_retry),
        ]
    )

    return argv


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        first = args[0]
        if first in SUBCOMMANDS:
            return cli_main(args)
        return cli_main(["watch", *args])
    return cli_main(build_default_watch_argv())


if __name__ == "__main__":
    raise SystemExit(main())
