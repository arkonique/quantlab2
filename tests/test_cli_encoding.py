"""Terminal entry points retain Unicode JSON and diagnostics on Windows pipes."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from quantlab import cli


class CliEncodingTests(unittest.TestCase):
    def test_main_preserves_stringio_capture_and_unicode_values(self):
        with tempfile.TemporaryDirectory(prefix="quantlab-cli-capture-") as home:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                result = cli.main(["--home", home, "catalog"])
            self.assertEqual(result, 0, err.getvalue())
            self.assertEqual(len(json.loads(out.getvalue())), 140)
            self.assertIn("\u2192", out.getvalue())
            self.assertEqual(err.getvalue(), "")

    def test_main_reconfigures_cp1252_text_streams_to_strict_utf8(self):
        with tempfile.TemporaryDirectory(prefix="quantlab-cli-streams-") as home:
            out_bytes, err_bytes = io.BytesIO(), io.BytesIO()
            out = io.TextIOWrapper(out_bytes, encoding="cp1252", errors="strict")
            err = io.TextIOWrapper(err_bytes, encoding="cp1252", errors="strict")
            try:
                with redirect_stdout(out), redirect_stderr(err):
                    result = cli.main(["--home", home, "catalog"])
                out.flush()
                err.flush()
                self.assertEqual(result, 0)
                self.assertEqual(len(json.loads(out_bytes.getvalue().decode("utf-8", errors="strict"))), 140)
                self.assertIn("\u2192".encode("utf-8"), out_bytes.getvalue())
                self.assertEqual(out.errors, "strict")
                self.assertEqual(err.encoding, "utf-8")
                self.assertEqual(err_bytes.getvalue(), b"")
            finally:
                out.detach()
                err.detach()

    def test_subprocess_catalog_and_argparse_error_are_utf8_under_cp1252(self):
        root = Path(__file__).resolve().parents[1]
        program = "import sys;sys.path.insert(0,sys.argv.pop(1));from quantlab.cli import main;raise SystemExit(main(sys.argv[1:]))"
        environment = dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="cp1252")
        with tempfile.TemporaryDirectory(prefix="quantlab-cli-pipe-") as temporary:
            result = subprocess.run([sys.executable, "-I", "-c", program, str(root), "--home", str(Path(temporary) / "state"), "catalog"],
                                    cwd=temporary, env=environment, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
            self.assertEqual(len(json.loads(result.stdout.decode("utf-8", errors="strict"))), 140)
            self.assertIn("\u2192".encode("utf-8"), result.stdout)
            invalid = subprocess.run([sys.executable, "-I", "-c", program, str(root), "invalid\u2192command"],
                                     cwd=temporary, env=environment, capture_output=True, timeout=30)
            self.assertEqual(invalid.returncode, 2)
            self.assertIn("invalid\u2192command", invalid.stderr.decode("utf-8", errors="strict"))


if __name__ == "__main__":
    unittest.main()
