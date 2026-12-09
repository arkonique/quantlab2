"""One selected home, nondestructive layout and data-only installed settings."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import research_runtime, user_paths
from quantlab.store import Store


class UserPathsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="quantlab-user-paths-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.app = self.root / "application"
        self.app.mkdir()
        (self.app / ".git").mkdir()
        self.home = self.root / "chosen home"

    def installed(self, value=None):
        value = {"schema": "quantlab2.installed.v1", "state_directory": str(self.home)} if value is None else value
        (self.app / user_paths.SETTINGS).write_text(json.dumps(value), encoding="utf-8")

    def test_explicit_then_environment_then_installed_then_checkout(self):
        other = self.root / "environment"
        self.assertEqual(user_paths.resolve_home(app_root=self.app, environ={}), self.app / ".quantlab")
        self.installed()
        self.assertEqual(user_paths.resolve_home(app_root=self.app, environ={}), self.home)
        self.assertEqual(user_paths.resolve_home(app_root=self.app, environ={"QUANTLAB_HOME": str(other)}), other)
        self.assertEqual(user_paths.resolve_home(self.root / "explicit", app_root=self.app,
                         environ={"QUANTLAB_HOME": str(other)}), self.root / "explicit")
        self.assertFalse(self.home.exists())

    def test_corrupt_relative_extra_or_duplicate_manifest_never_silently_opens_new_home(self):
        documents = ["{}", "[]", '{"schema":"quantlab2.installed.v1","state_directory":"relative"}',
                     json.dumps({"schema": "quantlab2.installed.v1", "state_directory": str(self.home), "unexpected": True}),
                     '{"schema":"wrong","schema":"quantlab2.installed.v1","state_directory":' + json.dumps(str(self.home)) + '}']
        for text in documents:
            (self.app / user_paths.SETTINGS).write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "explicit --home"):
                user_paths.resolve_home(app_root=self.app, environ={})
            self.assertFalse(self.home.exists())
        self.assertEqual(user_paths.resolve_home(self.home, app_root=self.app, environ={}), self.home)

    @unittest.skipUnless(os.name == "nt", "Windows portable default")
    def test_portable_default_matches_windows_home_and_worktree_git_file_is_checkout(self):
        (self.app / ".git").rmdir()
        local=self.root/'local application data'
        self.assertEqual(user_paths.resolve_home(app_root=self.app,environ={'LOCALAPPDATA':str(local)}),
                         local/'QuantLab2/state')
        self.assertFalse(local.exists())
        (self.app/'.git').write_text('gitdir: not-read-or-executed',encoding='utf-8')
        self.assertEqual(user_paths.resolve_home(app_root=self.app,environ={'LOCALAPPDATA':str(local)}),
                         self.app/'.quantlab')

    def test_store_and_runtime_share_installed_home_and_preserve_existing_content(self):
        self.installed()
        self.home.mkdir()
        marker = self.home / "my-unmoved-file"
        marker.write_bytes(b"retain")
        with patch.object(user_paths, "ROOT", self.app), patch.dict(os.environ, {}, clear=True):
            store = Store()
            self.assertEqual(store.home, self.home)
            self.assertEqual(research_runtime._home(None), self.home / "research-runtime")
            store.set_setting("saved", {"unchanged": True})
            self.assertEqual(Store().setting("saved"), {"unchanged": True})
        self.assertEqual(marker.read_bytes(), b"retain")
        self.assertTrue(all((self.home / name).is_dir() for name in user_paths.USER_FOLDERS))
        self.assertFalse((self.app / ".quantlab").exists())

    def test_layout_file_conflict_is_detected_before_creating_any_missing_folders(self):
        self.home.mkdir()
        (self.home / "config").write_text("keep this file", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "occupied"):
            Store(self.home)
        self.assertEqual((self.home / "config").read_text(), "keep this file")
        self.assertEqual([p.name for p in self.home.iterdir()], ["config"])


if __name__ == "__main__":
    unittest.main()
