"""fast_zip_unpack package."""

from .core import (
    ZipEntry,
    extract_entries,
    extract_entries_fast,
    inspect_zip,
    unwrap_single_file,
    unwrap_single_stored_file,
)
from .folder import process_folder_once, process_zip_file, watch_folder, watch_folders

__all__ = [
    "ZipEntry",
    "extract_entries",
    "extract_entries_fast",
    "inspect_zip",
    "process_folder_once",
    "process_zip_file",
    "unwrap_single_file",
    "unwrap_single_stored_file",
    "watch_folder",
    "watch_folders",
]
