"""Installed resource discovery stays independent of checkout paths and cwd."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from quantlab import resources


class PythonResourceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="quantlab-python-resources-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.package = self.root / "application" / "quantlab"
        self.package.mkdir(parents=True)

    def test_checkout_fallback_is_module_relative_and_does_not_use_cwd(self):
        with patch.object(resources, "PACKAGE_DIRECTORY", self.package):
            self.assertEqual(resources.bundle_root(), self.package.parent)

    def test_installed_bundle_uses_the_versioned_resource_marker(self):
        bundled = self.package / "_bundle"
        bundled.mkdir()
        (bundled / "python-bundle.json").write_text(json.dumps({"schema": resources.BUNDLE_SCHEMA, "version": "test"}))
        with patch.object(resources, "PACKAGE_DIRECTORY", self.package):
            self.assertEqual(resources.bundle_root(), bundled)

    def test_incomplete_or_invalid_bundles_never_fall_back_to_site_packages(self):
        bundled = self.package / "_bundle"
        bundled.mkdir()
        marker = bundled / "python-bundle.json"
        with patch.object(resources, "PACKAGE_DIRECTORY", self.package):
            with self.assertRaisesRegex(RuntimeError, "reinstall the wheel"):
                resources.bundle_root()
            for document in ("not JSON", "[]", "{}", '{"schema":"wrong"}'):
                marker.write_text(document)
                with self.subTest(document=document), self.assertRaisesRegex(RuntimeError, "reinstall the wheel"):
                    resources.bundle_root()

    def test_installed_resource_imports_and_service_catalog_work_outside_the_checkout(self):
        # Reproduce the wheel's resource layout without native binaries or user data.
        checkout = Path(__file__).resolve().parents[1]
        for source in (checkout / "quantlab").glob("*.py"):
            shutil.copy2(source, self.package / source.name)
        bundled = self.package / "_bundle"
        bundled.mkdir()
        for name in ("data", "core", "runtime"):
            shutil.copytree(checkout / name, bundled / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copytree(self.package, bundled / "quantlab", ignore=shutil.ignore_patterns("_bundle", "__pycache__", "*.pyc"))
        (bundled / "python-bundle.json").write_text(json.dumps({"schema": resources.BUNDLE_SCHEMA}))
        outside = self.root / "outside"
        outside.mkdir()
        program = """
import hashlib, json, pathlib, sys
sys.path.insert(0, sys.argv[1])
from quantlab import resources, native, connectors, user_paths, research_runtime, python_to_cpp
from quantlab import atlantis_curve_data, us_traffic_data, news_data, saron_data, saron_corrections, sharadar, ibkr_gateway, reference_data, world_monitor_data, listeners
from quantlab.service import Service
from quantlab.store import ROOT
expected = pathlib.Path(sys.argv[1]).resolve() / 'quantlab' / '_bundle'
assert resources.bundle_root() == expected == ROOT == native.ROOT == user_paths.ROOT
assert connectors.CATALOG_PATH == expected / 'data' / 'catalog.json'
assert research_runtime.RECIPE == expected / 'runtime' / 'research'
assert python_to_cpp.CORE_INCLUDE_DIR == expected / 'core'
assert atlantis_curve_data._MANIFEST_PATH.is_relative_to(expected)
assert us_traffic_data.REGISTRY_PATH.is_relative_to(expected)
assert news_data.REGISTRY.is_relative_to(expected)
assert sharadar.ROOT == ibkr_gateway.ROOT == expected
assert saron_data._MANIFEST_BYTES and saron_corrections._MANIFEST_BYTES
installed_source = pathlib.Path(connectors.__file__).read_bytes()
assert installed_source == (ROOT / 'quantlab' / 'connectors.py').read_bytes()
service = Service(pathlib.Path(sys.argv[2]))
catalog = service.catalog()
assert len(catalog) >= 140 and len(native.definitions()) >= 60
assert reference_data.definitions()
assert all(pathlib.Path(module.__file__).resolve().is_relative_to(pathlib.Path(sys.argv[1]).resolve()) for module in (resources, native, connectors, world_monitor_data, listeners))
print(json.dumps({'catalog_count':len(catalog), 'method_count':len(native.definitions()), 'outside_checkout':True}))
"""
        result = subprocess.run([sys.executable, "-I", "-c", program, str(self.package.parent), str(self.root / "state")],
                                cwd=outside, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["outside_checkout"])
        self.assertFalse((outside / ".quantlab").exists())
        self.assertFalse((bundled / ".quantlab").exists())


if __name__ == "__main__":
    unittest.main()
