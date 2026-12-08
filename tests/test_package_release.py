"""Release input checks without building an archive or reading private values."""
from pathlib import Path
import tempfile
import unittest

from scripts import package_release as release


class ReleaseInputsTests(unittest.TestCase):
    def test_source_inventory_keeps_buildable_ui_and_notices_but_excludes_private_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            public = set(release.REQUIRED_FILES) | {
                "ui/workflow/src/index.jsx", "ui/workflow/package-lock.json", "ui/workflow/build.mjs",
                "web/vendor/plotly/LICENSE", "quantlab/global_shipping_data.py", "quantlab/shipping_data.py",
                "data/global_shipping_sources.json", "runtime/research/Dockerfile", "tests/fixture.json"}
            private = {".env", "QuantLab2.api-config.json", "ui/workflow/.env", "scripts/.env.production",
                       "data/QuantLab2.api-config.json", "docs/keys.API-CONFIG.JSON", "docs/QuantLab2.keys.md",
                       "ui/workflow/node_modules/react/index.js", "core/build/private.txt", "ui/workflow/build/private.txt",
                       "quantlab/__pycache__/store.pyc", "data/registry.sqlite3", "data/registry.sqlite3-wal",
                       "data/cache.DB", "scripts/.venv/pyvenv.cfg", "data/.quantlab/blobs/private.json",
                       "desktop/sdk.nupkg", "build/private.txt", "books/private.pdf"}
            for name in public | private:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"synthetic fixture")
            actual = {path.relative_to(root).as_posix() for path in release.release_files(root)}
            self.assertEqual(actual, public)

    def test_missing_manual_or_vendor_notice_stops_packaging_before_archive_creation(self):
        for omitted in ("docs/manuals/pdf/TUTORIAL_WORKBOOK.pdf", "web/vendor/workflow/LICENSES.txt",
                        "desktop/WEBVIEW2-NOTICE.txt"):
            with self.subTest(omitted=omitted), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                for name in release.REQUIRED_FILES:
                    if name == omitted:
                        continue
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"synthetic fixture")
                with self.assertRaisesRegex(RuntimeError, "Required release file missing"):
                    release.release_files(root)
                self.assertFalse((root / "releases").exists())
