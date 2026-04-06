from __future__ import annotations

import os
import unittest

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fast_zip_unpack.entrypoint import build_default_watch_argv  # noqa: E402


class TestEntrypointEnv(unittest.TestCase):
    def test_default_argv(self) -> None:
        backup = dict(os.environ)
        try:
            for key in list(os.environ.keys()):
                if key.startswith("FZU_"):
                    os.environ.pop(key, None)
            argv = build_default_watch_argv()
            self.assertEqual("watch", argv[0])
            self.assertEqual("/data", argv[1])
            self.assertIn("--recursive", argv)
            self.assertNotIn("--delete-source", argv)
        finally:
            os.environ.clear()
            os.environ.update(backup)

    def test_env_overrides(self) -> None:
        backup = dict(os.environ)
        try:
            os.environ["FZU_WATCH_FOLDERS"] = "/a,/b;/c"
            os.environ["FZU_RECURSIVE"] = "0"
            os.environ["FZU_DELETE_SOURCE"] = "1"
            os.environ["FZU_OUTPUT_DIR"] = "/out"
            os.environ["FZU_STABLE_SECONDS"] = "120"
            os.environ["FZU_SCAN_INTERVAL"] = "15"
            os.environ["FZU_ERROR_RETRY_SECONDS"] = "600"

            argv = build_default_watch_argv()
            self.assertEqual(["watch", "/a", "/b", "/c"], argv[:4])
            self.assertIn("-o", argv)
            self.assertIn("/out", argv)
            self.assertNotIn("--recursive", argv)
            self.assertIn("--delete-source", argv)
            self.assertIn("120.0", argv)
            self.assertIn("15.0", argv)
            self.assertIn("600.0", argv)
        finally:
            os.environ.clear()
            os.environ.update(backup)


if __name__ == "__main__":
    unittest.main()
