from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fast_zip_unpack.cli import main as cli_main  # noqa: E402
from fast_zip_unpack.core import _decode_name, extract_entries, inspect_zip, unwrap_single_file  # noqa: E402
from fast_zip_unpack.folder import process_folder_once, watch_folder, watch_folders  # noqa: E402


class TestFastZipUnpack(unittest.TestCase):
    def test_inspect_zip_and_methods(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)
            zip_path = temp_dir / "mix.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("video.mkv", b"A" * 1024, compress_type=zipfile.ZIP_STORED)
                zf.writestr("meta.txt", b"B" * 128, compress_type=zipfile.ZIP_DEFLATED)

            entries = inspect_zip(zip_path)
            self.assertEqual(2, len(entries))
            names = {e.name: e for e in entries}
            self.assertEqual(0, names["video.mkv"].compression_method)
            self.assertTrue(names["video.mkv"].quick_extractable)
            self.assertEqual("copy", names["video.mkv"].extraction_mode)
            self.assertEqual(8, names["meta.txt"].compression_method)
            self.assertFalse(names["meta.txt"].quick_extractable)
            self.assertTrue(names["meta.txt"].extractable)
            self.assertEqual("inflate", names["meta.txt"].extraction_mode)

    def test_unwrap_single_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)
            zip_path = temp_dir / "single.zip"
            payload = b"0123456789" * 2048

            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("movie.mkv", payload, compress_type=zipfile.ZIP_STORED)

            out_path = temp_dir / "out.mkv"
            produced = unwrap_single_file(zip_path, out_path)
            self.assertEqual(out_path, produced)
            self.assertEqual(payload, out_path.read_bytes())

    def test_extract_entries_supports_deflate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)
            zip_path = temp_dir / "deflate.zip"
            payload = (b"FRAME" * 1024) + (b"X" * 1024 * 128)

            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("movie.mkv", payload, compress_type=zipfile.ZIP_DEFLATED)

            out_dir = temp_dir / "out"
            extracted, skipped = extract_entries(zip_path, out_dir)
            self.assertEqual(1, len(extracted))
            self.assertEqual([], skipped)
            self.assertEqual(payload, extracted[0].read_bytes())

    def test_cli_extract_keeps_source_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)
            zip_path = temp_dir / "default_keep.zip"
            payload = b"A" * (256 * 1024)

            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("movie.mkv", payload, compress_type=zipfile.ZIP_DEFLATED)

            out_dir = temp_dir / "out"
            code = cli_main(["extract", str(zip_path), "-o", str(out_dir)])
            self.assertEqual(0, code)
            self.assertTrue(zip_path.exists())
            self.assertEqual(payload, (out_dir / "movie.mkv").read_bytes())

    def test_cli_extract_delete_source(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)
            zip_path = temp_dir / "delete_source.zip"
            payload = b"B" * (128 * 1024)

            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("movie.mkv", payload, compress_type=zipfile.ZIP_DEFLATED)

            out_dir = temp_dir / "out"
            code = cli_main(["extract", str(zip_path), "-o", str(out_dir), "--delete-source"])
            self.assertEqual(0, code)
            self.assertFalse(zip_path.exists())
            self.assertEqual(payload, (out_dir / "movie.mkv").read_bytes())

    def test_process_folder_once(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)
            in_dir = temp_dir / "in"
            out_dir = temp_dir / "out"
            in_dir.mkdir()
            out_dir.mkdir()

            payload_a = b"A" * (64 * 1024)
            payload_b = b"B" * (96 * 1024)
            zip_a = in_dir / "a.zip"
            zip_b = in_dir / "b.zip"

            with zipfile.ZipFile(zip_a, "w") as zf:
                zf.writestr("a.mkv", payload_a, compress_type=zipfile.ZIP_STORED)
            with zipfile.ZipFile(zip_b, "w") as zf:
                zf.writestr("b.mkv", payload_b, compress_type=zipfile.ZIP_DEFLATED)

            ok, failed = process_folder_once(in_dir, output_dir=out_dir)
            self.assertEqual(2, ok)
            self.assertEqual(0, failed)
            self.assertEqual(payload_a, (out_dir / "a.mkv").read_bytes())
            self.assertEqual(payload_b, (out_dir / "b.mkv").read_bytes())
            self.assertTrue(zip_a.exists())
            self.assertTrue(zip_b.exists())

    def test_process_folder_once_delete_source(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)
            in_dir = temp_dir / "in"
            out_dir = temp_dir / "out"
            in_dir.mkdir()
            out_dir.mkdir()

            payload = b"Y" * (64 * 1024)
            zip_path = in_dir / "c.zip"

            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("c.mkv", payload, compress_type=zipfile.ZIP_STORED)

            ok, failed = process_folder_once(in_dir, output_dir=out_dir, keep_source=False)
            self.assertEqual(1, ok)
            self.assertEqual(0, failed)
            self.assertEqual(payload, (out_dir / "c.mkv").read_bytes())
            self.assertFalse(zip_path.exists())

    def test_process_folder_once_default_output_is_same_folder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)
            in_dir = temp_dir / "in"
            in_dir.mkdir()

            payload = b"Z" * (32 * 1024)
            zip_path = in_dir / "movie.zip"

            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("movie.mkv", payload, compress_type=zipfile.ZIP_DEFLATED)

            ok, failed = process_folder_once(in_dir)
            self.assertEqual(1, ok)
            self.assertEqual(0, failed)
            self.assertEqual(payload, (in_dir / "movie.mkv").read_bytes())
            self.assertTrue(zip_path.exists())

    def test_decode_name_gb18030_fallback(self) -> None:
        raw = "魔力歌先生：发布会.mkv".encode("gb18030")
        decoded = _decode_name(raw, flags=0)
        self.assertEqual("魔力歌先生：发布会.mkv", decoded)

    def test_decode_name_cp437_default_when_not_gbk_mojibake(self) -> None:
        raw = "café.mkv".encode("cp437")
        decoded = _decode_name(raw, flags=0)
        self.assertEqual("café.mkv", decoded)

    def test_watch_folder_parameter_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            with self.assertRaises(ValueError):
                watch_folder(folder, stable_seconds=-1, scan_interval=1)
            with self.assertRaises(ValueError):
                watch_folder(folder, stable_seconds=1, scan_interval=0)
            with self.assertRaises(ValueError):
                watch_folder(folder, stable_seconds=1, scan_interval=1, error_retry_seconds=0)
            with self.assertRaises(ValueError):
                watch_folders([], stable_seconds=1, scan_interval=1)


if __name__ == "__main__":
    unittest.main()
