"""Installer integrity, isolation, resume and credential-output boundaries."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

from scripts import install_user as installer
import quantlab
from quantlab.service import Service
from quantlab.store import Store


SECRET = "SYNTHETIC-INSTALLER-SECRET-DO-NOT-ECHO"


def release_files(version="1.2.3", native=False):
    files = {name: b"# synthetic verified release\n" for name in installer.REQUIRED}
    files["quantlab/__init__.py"] = f'__version__ = "{version}"\n'.encode()
    files["requirements-solver.txt"] = b"# solver\nnumpy==2.5.4\nscipy==1.18.1\n"
    files["build/quantlab-core.exe"] = b"synthetic-engine-not-executable"
    if native:
        files["build/QuantLab2.exe"] = b"synthetic-desktop-not-executable"
    return files


def make_archive(path, files=None, manifest=None, extra=None):
    files = files if files is not None else release_files()
    manifest = manifest if manifest is not None else {
        name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(installer.PREFIX + name, data)
        archive.writestr(installer.PREFIX + installer.MANIFEST,
                         manifest if isinstance(manifest, str) else json.dumps(manifest))
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return path


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="quantlab-installer-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = make_archive(self.root / "release.zip")
        self.install_root = self.root / "install"
        self.state = self.root / "state"
        self.args = argparse.Namespace(archive=str(self.archive), install_root=str(self.install_root),
                                      state_directory=str(self.state), api_config=None,
                                      skip_solver=True, no_launch=True, no_shortcuts=True, ibkr="keep")

    def install_offline(self):
        with patch.object(installer, "ensure_environment", return_value=self.root / "mock-python"), \
             patch.object(installer, "install_solver", return_value=False), \
             patch.object(installer, "_run", return_value=subprocess.CompletedProcess([], 0,
                          b'{"choice":"disabled","status":"disabled","enabled":false}', b"")), \
             patch.object(installer.subprocess, "Popen") as launch, \
             patch.object(installer, "create_shortcuts") as shortcuts:
            result = installer.install(self.args)
            launch.assert_not_called()
            shortcuts.assert_not_called()
            return result

    def inspect(self):
        with zipfile.ZipFile(self.archive) as archive:
            return installer.inspect_archive(archive)

    def test_verified_install_has_versioned_application_and_separate_untouched_state(self):
        self.state.mkdir()
        marker = self.state / "existing-research.txt"
        marker.write_text("retain research")
        result = self.install_offline()
        installed = self.install_root / "app/1.2.3"
        self.assertEqual(Path(result["installed_dir"]), installed)
        self.assertEqual(Path(result["state_directory"]), self.state)
        self.assertFalse(result["solver_installed"])
        self.assertFalse(result["desktop_available"])
        self.assertFalse(result["config_imported"])
        self.assertEqual(marker.read_text(), "retain research")
        self.assertEqual((installed / "build/quantlab-core.exe").read_bytes(),
                         release_files()["build/quantlab-core.exe"])
        settings = json.loads((installed / installer.SETTINGS).read_text())
        self.assertEqual(settings["state_directory"], str(self.state))

    def test_resume_reuses_identical_files_and_does_not_replace_them(self):
        result = self.install_offline()
        engine = Path(result["installed_dir"]) / "build/quantlab-core.exe"
        stat_before = engine.stat()
        self.assertEqual(self.install_offline()["installed_dir"], result["installed_dir"])
        self.assertEqual(engine.stat().st_mtime_ns, stat_before.st_mtime_ns)
        self.assertEqual(engine.stat().st_ino, stat_before.st_ino)

    def test_mismatched_existing_file_fails_before_extracting_earlier_files(self):
        installed = self.install_root / "app/1.2.3"
        engine = installed / "build/quantlab-core.exe"
        engine.parent.mkdir(parents=True)
        engine.write_bytes(b"keep my modification")
        with self.assertRaisesRegex(installer.InstallerError, "existing installation file"):
            self.install_offline()
        self.assertEqual(engine.read_bytes(), b"keep my modification")
        self.assertFalse((installed / "quantlab/__init__.py").exists())
        self.assertFalse(self.state.exists())

    def test_second_version_preserves_previous_version_and_same_state(self):
        self.install_offline()
        make_archive(self.archive, release_files("1.2.4"))
        result = self.install_offline()
        self.assertEqual(result["version"], "1.2.4")
        self.assertTrue((self.install_root / "app/1.2.3/QuantLab2.cmd").is_file())
        self.assertTrue((self.install_root / "app/1.2.4/QuantLab2.cmd").is_file())

    def test_same_version_cannot_silently_change_its_state_directory(self):
        self.install_offline()
        self.args.state_directory = str(self.root / "another-state")
        with self.assertRaises(installer.InstallerError):
            self.install_offline()
        self.assertFalse((self.root / "another-state").exists())

    def test_upgrade_without_state_argument_remembers_custom_home_and_existing_files(self):
        self.install_offline()
        (self.state / ".env").write_text("SYNTHETIC_KEY=retained", encoding="utf-8")
        (self.state / "workflows/my-workflow.json").write_text('{"keep":true}', encoding="utf-8")
        self.args.state_directory = None
        make_archive(self.archive, release_files("1.2.4"))
        result = self.install_offline()
        self.assertEqual(Path(result["state_directory"]), self.state)
        self.assertEqual((self.state / ".env").read_text(), "SYNTHETIC_KEY=retained")
        self.assertEqual((self.state / "workflows/my-workflow.json").read_text(), '{"keep":true}')
        self.assertEqual(json.loads((self.install_root / installer.USER_PATHS).read_text()),
                         {"schema": "quantlab2.user-paths.v1", "state_directory": str(self.state)})
        self.assertTrue(all((self.state / name).is_dir() for name in installer.USER_FOLDERS))

    def test_legacy_upgrade_discovers_latest_manifest_without_moving_old_home(self):
        for version in ("1.2.9", "1.2.10"):
            folder = self.install_root / "app" / version
            folder.mkdir(parents=True)
            (folder / installer.SETTINGS).write_text(json.dumps({"schema": "quantlab2.installed.v1",
                 "state_directory": str(self.root / ("home-" + version))}), encoding="utf-8")
        self.assertEqual(installer.default_state_directory(self.install_root), self.root / "home-1.2.10")
        self.assertFalse((self.root / "home-1.2.10").exists())

    def test_explicit_new_home_for_new_version_preserves_old_home_and_updates_only_preference(self):
        self.install_offline()
        marker = self.state / "my-study.txt"
        marker.write_text("old study", encoding="utf-8")
        previous = (self.install_root / "app/1.2.3" / installer.SETTINGS).read_bytes()
        new_home = self.root / "new separate home"
        self.args.state_directory = str(new_home)
        make_archive(self.archive, release_files("1.2.4"))
        self.install_offline()
        self.assertEqual(marker.read_text(), "old study")
        self.assertFalse((new_home / marker.name).exists())
        self.assertEqual((self.install_root / "app/1.2.3" / installer.SETTINGS).read_bytes(), previous)
        self.assertEqual(installer.default_state_directory(self.install_root), new_home)

    def test_invalid_saved_preference_or_user_folder_collision_stops_before_extraction(self):
        self.install_root.mkdir()
        preference = self.install_root / installer.USER_PATHS
        preference.write_text('{"schema":"quantlab2.user-paths.v1","state_directory":"relative"}', encoding="utf-8")
        with self.assertRaisesRegex(installer.InstallerError, "Saved user-folder"):
            self.install_offline()
        self.assertFalse(self.state.exists())
        self.assertFalse((self.install_root / "app").exists())
        preference.unlink()
        self.state.mkdir()
        (self.state / "custom_nodes").write_text("retain", encoding="utf-8")
        with self.assertRaisesRegex(installer.InstallerError, "occupied"):
            self.install_offline()
        self.assertFalse((self.install_root / "app").exists())
        self.assertEqual((self.state / "custom_nodes").read_text(), "retain")

    def test_unsafe_archive_paths_and_windows_aliases_are_rejected_before_writes(self):
        bad = ("../escape", "/absolute", "C:/absolute", "a\\b", "a//b", "a/./b",
               "a/../b", "file:stream", "CON.txt", "a/NUL", "trailing.", "space ", "bad\x01")
        for relative in bad:
            with self.subTest(relative=relative):
                files = release_files() | {relative: b"unsafe"}
                make_archive(self.archive, files)
                with self.assertRaises(installer.InstallerError):
                    self.install_offline()
                self.assertFalse(self.install_root.exists())

    def test_checksum_missing_file_and_unlisted_file_fail_before_any_install(self):
        files = release_files()
        manifest = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
        bad_manifest = dict(manifest)
        bad_manifest["build/quantlab-core.exe"] = "0" * 64
        cases = ((files, bad_manifest, None), (files, manifest, {"QuantLab2/extra.py": b"extra"}),
                 ({k: v for k, v in files.items() if k != "quantlab/cli.py"}, manifest, None))
        for content, inventory, extra in cases:
            make_archive(self.archive, content, inventory, extra)
            with self.assertRaises(installer.InstallerError):
                self.install_offline()
            self.assertFalse(self.install_root.exists())

    def test_duplicate_manifest_keys_and_case_aliases_fail(self):
        make_archive(self.archive, manifest='{"same":"first","same":"second"}')
        with self.assertRaisesRegex(installer.InstallerError, "duplicate"):
            self.inspect()
        make_archive(self.archive, release_files() | {"QUANTLAB/__INIT__.PY": b"alias"})
        with self.assertRaisesRegex(installer.InstallerError, "conflicting"):
            self.inspect()

    def test_archive_symlink_and_file_directory_collisions_fail(self):
        make_archive(self.archive)
        info = zipfile.ZipInfo("QuantLab2/link")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(self.archive, "a") as archive:
            archive.writestr(info, "../../outside")
        with self.assertRaisesRegex(installer.InstallerError, "link"):
            self.inspect()
        make_archive(self.archive, release_files() | {"nested": b"file", "nested/child": b"conflict"})
        with self.assertRaisesRegex(installer.InstallerError, "conflicting"):
            self.inspect()

    def test_existing_symlink_or_junction_ancestor_cannot_redirect_install(self):
        outside = self.root / "outside"
        outside.mkdir()
        try:
            self.install_root.symlink_to(outside, target_is_directory=True)
        except OSError:
            # Windows normally requires elevated symlink permission. The same
            # lstat branch is verified without creating a real profile link.
            fake = argparse.Namespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
            with patch.object(Path, "lstat", return_value=fake), \
                 self.assertRaisesRegex(installer.InstallerError, "reparse"):
                installer._safe_existing_path(self.install_root)
        else:
            with self.assertRaisesRegex(installer.InstallerError, "symlinks"):
                self.install_offline()
        self.assertEqual(list(outside.iterdir()), [])

    def test_state_cannot_live_inside_versioned_application(self):
        self.args.state_directory = str(self.install_root / "app/state")
        with self.assertRaisesRegex(installer.InstallerError, "separate"):
            self.install_offline()
        self.assertFalse(self.install_root.exists())

    def test_python_minimum_and_64_bit_are_checked_before_writes(self):
        with patch.object(installer.sys, "version_info", (3, 11)), \
             self.assertRaisesRegex(installer.InstallerError, "3.12"):
            self.install_offline()
        with patch.object(installer.sys, "maxsize", 2**31 - 1), \
             self.assertRaisesRegex(installer.InstallerError, "64-bit"):
            self.install_offline()
        self.assertFalse(self.install_root.exists())

    def test_installed_launchers_share_state_and_keep_shell_and_native_separate(self):
        make_archive(self.archive, release_files(native=True))
        result = self.install_offline()
        self.assertTrue(result["desktop_available"])
        self.assertFalse((Path(result["installed_dir"]) / "QuantLab2-Web.cmd").exists())
        runtime = (Path(result["installed_dir"]) / installer.RUNTIME).read_text()
        runtime_path = Path(result["installed_dir"]) / installer.RUNTIME
        for flag, expected in (("--shell", ["shell"]),):
            with patch.object(sys, "argv", [str(runtime_path), flag]), \
                 patch.object(sys, "path", list(sys.path)), patch.dict(os.environ), \
                 patch.object(os, "chdir"), patch.object(runpy, "run_module") as module:
                exec(compile(runtime, str(runtime_path), "exec"), {"__file__": str(runtime_path)})
                self.assertEqual(sys.argv, ["quantlab", "--home", str(self.state), *expected])
                self.assertEqual(os.environ["QUANTLAB_HOME"], str(self.state))
                module.assert_called_once_with("quantlab", run_name="__main__")
        with patch.object(sys, "argv", [str(runtime_path)]), \
             patch.object(subprocess, "call", return_value=0) as native, \
             self.assertRaises(SystemExit) as exited:
            exec(compile(runtime, str(runtime_path), "exec"), {"__file__": str(runtime_path)})
        self.assertEqual(exited.exception.code, 0)
        command = native.call_args.args[0]
        self.assertTrue(Path(command[0]).samefile(Path(result["installed_dir"]) / "build/QuantLab2.exe"))
        self.assertEqual(command[1:6], ["--home", str(self.state), "--python", sys.executable,
                                       "--app-root"])
        self.assertTrue(Path(command[6]).samefile(Path(result["installed_dir"])))
        self.assertIn('.venv\\Scripts\\python.exe', Path(result["launcher"]).read_text())

    def test_compute_budget_persisted_in_user_state_during_install(self):
        self.args.cpu_threads = 4
        self.args.max_memory_mb = 4096
        self.args.gpu_mode = "cpu_only"
        self.args.gpu_device = -1
        result = self.install_offline()
        compute_file = self.state / "config" / "compute.json"
        self.assertTrue(compute_file.is_file())
        saved = json.loads(compute_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["cpu_threads"], 4)
        self.assertEqual(saved["max_memory_mb"], 4096)
        self.assertEqual(saved["gpu_mode"], "cpu_only")
        self.assertEqual(result["compute_config"]["cpu_threads"], 4)
        self.assertTrue((self.state / "cache").is_dir())
        self.assertTrue((self.state / "listeners").is_dir())

    def test_existing_venv_cannot_include_global_site_packages(self):
        installed = self.root / "application"
        folder = installed / ".venv"
        python = installer._venv_python(folder)
        python.parent.mkdir(parents=True)
        python.write_bytes(b"not executed")
        (folder / "pyvenv.cfg").write_text("include-system-site-packages = true\n")
        with patch.object(installer, "_run") as run, \
             self.assertRaisesRegex(installer.InstallerError, "exclude global"):
            installer.ensure_environment(installed)
        run.assert_not_called()

    def test_state_file_and_existing_directory_alias_fail_before_extraction(self):
        self.state.write_text("keep existing file")
        with self.assertRaises(installer.InstallerError):
            self.install_offline()
        self.assertFalse(self.install_root.exists())
        self.assertEqual(self.state.read_text(), "keep existing file")
        self.state.unlink()
        folder_alias = self.install_root / "app/1.2.3/quantlab"
        folder_alias.parent.mkdir(parents=True)
        folder_alias.write_text("keep directory alias")
        with self.assertRaises(installer.InstallerError):
            self.install_offline()
        self.assertEqual(folder_alias.read_text(), "keep directory alias")
        self.assertFalse((folder_alias.parent / "build").exists())

    def test_config_import_uses_installed_interpreter_and_never_returns_child_output(self):
        config = self.root / "private.json"
        config.write_text(json.dumps({"credentials": SECRET}))
        self.args.api_config = str(config)
        python = self.root / "mock-python"
        with patch.object(installer, "ensure_environment", return_value=python), \
             patch.object(installer, "install_solver", return_value=False), \
             patch.object(installer, "configure_ibkr", return_value={"choice":"keep","status":"unchanged"}), \
             patch.object(installer, "_run", return_value=subprocess.CompletedProcess([], 0, SECRET.encode(), SECRET.encode())) as run:
            result = installer.install(self.args)
        command, cwd, _ = run.call_args.args
        self.assertEqual(command[0], str(python))
        self.assertEqual(command[-5:], ["--home", str(self.state), "setup", "--config", str(config)])
        self.assertEqual(cwd, Path(result["installed_dir"]))
        self.assertTrue(result["config_imported"])
        self.assertNotIn(SECRET, json.dumps(result))

    def test_child_process_failure_never_echoes_secret_stdout_stderr_or_exception(self):
        args = ["--archive", str(self.archive), "--install-root", str(self.install_root),
                "--state-directory", str(self.state), "--no-launch", "--no-shortcuts"]
        stdout, stderr = io.StringIO(), io.StringIO()
        failure = subprocess.CalledProcessError(1, [SECRET], output=SECRET, stderr=SECRET)
        with patch.object(installer, "ensure_environment", side_effect=failure), \
             redirect_stdout(stdout), redirect_stderr(stderr):
            code = installer.main(args)
        self.assertEqual(code, 1)
        result = json.loads(stdout.getvalue())
        self.assertFalse(result["ok"])
        self.assertNotIn(SECRET, stdout.getvalue() + stderr.getvalue())
        self.assertTrue((self.install_root / "app/1.2.3/build/quantlab-core.exe").is_file())

    def test_solver_only_accepts_pins_and_uses_isolated_binary_pypi_without_profile_cache(self):
        installed = self.root / "application"
        installed.mkdir()
        (installed / "requirements-solver.txt").write_bytes(release_files()["requirements-solver.txt"])
        with patch.object(installer, "_run") as run:
            self.assertTrue(installer.install_solver(installed, self.root / "venv-python", False))
        command = run.call_args_list[0].args[0]
        for flag in ("-I", "--isolated", "--require-virtualenv", "--only-binary=:all:",
                     "--no-cache-dir", "--no-deps"):
            self.assertIn(flag, command)
        self.assertEqual(command[command.index("--index-url") + 1], "https://pypi.org/simple")
        with patch.dict(os.environ, {"PIP_EXTRA_INDEX_URL": "https://untrusted.invalid",
                                    "PYTHONPATH": "untrusted", "PIP_CONFIG_FILE": "private"}):
            env = installer._environment()
        self.assertNotIn("PIP_EXTRA_INDEX_URL", env)
        self.assertNotIn("PYTHONPATH", env)
        self.assertEqual(env["PIP_CONFIG_FILE"], os.devnull)
        for unsafe in ("numpy @ https://untrusted.invalid/file.whl", "--extra-index-url https://example.invalid",
                       "numpy==2.5.4\nscipy==1.18.1\nother==1.0", "numpy==2.5.4\nnumpy==2.5.4"):
            (installed / "requirements-solver.txt").write_text(unsafe)
            with self.assertRaises(installer.InstallerError):
                installer.solver_requirements(installed)

    def test_skip_solver_never_invokes_pip_and_reports_unavailable_solver(self):
        installed = self.root / "application"
        installed.mkdir()
        (installed / "requirements-solver.txt").write_bytes(release_files()["requirements-solver.txt"])
        with patch.object(installer, "_run", side_effect=installer.InstallerError("not installed")) as run:
            self.assertFalse(installer.install_solver(installed, self.root / "venv-python", True))
        self.assertEqual(run.call_count, 1)
        self.assertNotIn("pip", run.call_args.args[0])

    def test_local_venv_creation_does_not_use_global_site_packages_or_clear_existing_files(self):
        installed = self.root / "application"
        installed.mkdir()
        folder = installed / ".venv"
        process = subprocess.CompletedProcess([], 0, json.dumps({"version": [3, 14],
                    "prefix": str(folder), "base_prefix": str(self.root / "global-python")}).encode(), b"")
        with patch.object(installer.venv, "EnvBuilder") as builder, \
             patch.object(installer, "_run", return_value=process):
            python = installer.ensure_environment(installed)
        builder.assert_called_once_with(with_pip=True, symlinks=False, clear=False,
                                        system_site_packages=False)
        builder.return_value.create.assert_called_once_with(folder)
        self.assertTrue(python.is_relative_to(folder))

    def test_environment_verification_rejects_global_python(self):
        installed = self.root / "application"
        installed.mkdir()
        process = subprocess.CompletedProcess([], 0, json.dumps({"version": [3, 14],
                   "prefix": str(self.root), "base_prefix": str(self.root)}).encode(), b"")
        with patch.object(installer.venv, "EnvBuilder"), patch.object(installer, "_run", return_value=process), \
             self.assertRaisesRegex(installer.InstallerError, "own Python"):
            installer.ensure_environment(installed)

    def test_run_captures_child_output_and_sanitizes_nonzero_exit(self):
        completed = subprocess.CompletedProcess([SECRET], 1, SECRET.encode(), SECRET.encode())
        with patch.object(installer.subprocess, "run", return_value=completed) as run, \
             self.assertRaises(installer.InstallerError) as raised:
            installer._run(["application-python", "setup"], self.root, "Safe fixed error")
        self.assertEqual(str(raised.exception), "Safe fixed error")
        self.assertEqual(run.call_args.kwargs["stdout"], subprocess.PIPE)
        self.assertEqual(run.call_args.kwargs["stderr"], subprocess.PIPE)

    def execute_ibkr_code(self, choice, gateway=None):
        output, errors = io.StringIO(), io.StringIO()
        module = gateway or SimpleNamespace(install=Mock(side_effect=AssertionError("Gateway install must not run")))
        payload = io.StringIO(json.dumps({"state_home": str(self.state), "choice": choice}))
        with patch.object(sys, "stdin", payload), redirect_stdout(output), redirect_stderr(errors), \
             patch.object(quantlab, "ibkr_gateway", module, create=True), \
             patch.dict(sys.modules, {"quantlab.ibkr_gateway": module}):
            exec(compile(installer.IBKR_SETUP_CODE, "installed-ibkr-setup", "exec"), {})
        return json.loads(output.getvalue()), errors.getvalue(), module

    def seed_ibkr(self, enabled=None):
        service = Service(self.state)
        service.save_connection({"source_id":"ibkr_gateway", "credentials":{"port":"5000","tls_certificate_sha256":"b"*64},
            "entitlement":{"personal_use":True,"storage":True,"display":True,"redistribution":False}})
        if enabled is None:
            with service.store.connect() as db:
                db.execute("DELETE FROM settings WHERE key='ibkr_enabled'")
        else:
            service.store.set_setting("ibkr_enabled", enabled)
        return service

    def test_ibkr_parser_defaults_keep_and_accepts_only_declared_choices(self):
        self.assertEqual(installer.parser().parse_args(["--archive","release.zip"]).ibkr, "keep")
        for choice in ("keep", "disabled", "install"):
            self.assertEqual(installer.parser().parse_args(["--archive","release.zip","--ibkr",choice]).ibkr, choice)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            installer.parser().parse_args(["--archive","release.zip","--ibkr","auto"])

    def test_ibkr_choice_probe_is_read_only_and_preserves_legacy_intent(self):
        absent = self.root / "not-created"
        self.assertFalse(installer.ibkr_choice(absent)["existing"])
        self.assertFalse(absent.exists())
        service = self.seed_ibkr()
        with patch.object(Store, "credentials", side_effect=AssertionError("Do not decrypt during preference discovery")):
            legacy = installer.ibkr_choice(self.state)
            self.assertTrue(legacy["existing"])
            self.assertTrue(legacy["enabled"])
            self.assertFalse(legacy["preference_set"])
            service.store.set_setting("ibkr_enabled", False)
            self.assertFalse(installer.ibkr_choice(self.state)["enabled"])
            service.store.set_setting("ibkr_enabled", True)
            self.assertTrue(installer.ibkr_choice(self.state)["enabled"])

    def test_ibkr_existing_manifest_and_unreadable_preference_do_not_get_silently_disabled(self):
        marker = self.state / "ibkr-gateway/managed.json"
        marker.parent.mkdir(parents=True); marker.write_text("{}")
        self.assertTrue(installer.ibkr_choice(self.state)["managed"])
        service = Store(self.state)
        service.set_setting("ibkr_enabled", "invalid-preference")
        with patch.object(installer, "_run") as run:
            result = installer.configure_ibkr(self.root, self.root / "app-python", self.state, "keep")
        run.assert_not_called()
        self.assertEqual(result["status"], "unchanged")
        self.assertFalse(result["readable"])

    def test_ibkr_keep_preserves_saved_choice_and_legacy_connection_without_runtime_install(self):
        service = self.seed_ibkr()
        for preference in (None, False, True):
            if preference is not None:
                service.store.set_setting("ibkr_enabled", preference)
            before = service.store.credentials("ibkr_gateway")
            with patch.object(installer, "_run") as run:
                result = installer.configure_ibkr(self.root, self.root / "app-python", self.state, "keep")
            run.assert_not_called()
            self.assertEqual(result["status"], "unchanged")
            self.assertEqual(service.store.credentials("ibkr_gateway"), before)

    def test_ibkr_fresh_keep_persists_disabled_without_gateway_install_or_import(self):
        def installed_runtime(command, cwd, message, **options):
            self.assertEqual(json.loads(options["input_data"])["choice"], "disabled")
            result, _, gateway = self.execute_ibkr_code("disabled")
            gateway.install.assert_not_called()
            return subprocess.CompletedProcess(command, 0, json.dumps(result).encode(), b"")
        with patch.object(installer, "_run", side_effect=installed_runtime):
            result = installer.configure_ibkr(self.root, self.root / "app-python", self.state, "keep")
        self.assertFalse(Store(self.state).setting("ibkr_enabled"))
        self.assertEqual(result["choice"], "keep")
        self.assertTrue(result["defaulted"])
        self.assertFalse(result["enabled"])
        self.assertFalse((self.state / "ibkr-gateway").exists())

    def test_ibkr_opt_out_retains_credentials_and_never_installs_gateway(self):
        service = self.seed_ibkr(True)
        before = service.store.connections(), service.store.credentials("ibkr_gateway")
        result, _, gateway = self.execute_ibkr_code("disabled")
        gateway.install.assert_not_called()
        self.assertEqual(result["status"], "disabled")
        self.assertFalse(service.store.setting("ibkr_enabled"))
        self.assertEqual((service.store.connections(), service.store.credentials("ibkr_gateway")), before)

    def test_ibkr_opt_in_saves_complete_managed_connection_and_explicit_entitlement(self):
        service = self.seed_ibkr(False)
        credentials = {"port":"5002", "tls_certificate_sha256":"a"*64}
        gateway = SimpleNamespace(install=Mock(return_value={"installed":True,"credentials":credentials}))
        result, errors, _ = self.execute_ibkr_code("install", gateway)
        self.assertEqual(result["status"], "installed")
        self.assertTrue(service.store.setting("ibkr_enabled"))
        self.assertEqual(service.store.credentials("ibkr_gateway"), credentials)
        connection = service.connections()[0]
        self.assertEqual(connection["session_auth"]["session_login_url"], "https://localhost:5002")
        self.assertEqual(connection["entitlement"], {"personal_use":True,"storage":True,"display":True,"redistribution":False})
        gateway.install.assert_called_once()
        self.assertEqual(gateway.install.call_args.args, (str(self.state),))
        self.assertTrue(callable(gateway.install.call_args.kwargs["progress"]))
        self.assertNotIn("tls_certificate_sha256", json.dumps(result) + errors)

    def test_ibkr_module_failure_does_not_enable_or_replace_existing_connection(self):
        service = self.seed_ibkr(False)
        before = service.store.credentials("ibkr_gateway")
        gateway = SimpleNamespace(install=Mock(side_effect=RuntimeError(SECRET)))
        output, errors = io.StringIO(), io.StringIO()
        with patch.object(sys, "stdin", io.StringIO(json.dumps({"state_home":str(self.state),"choice":"install"}))), \
             redirect_stdout(output), redirect_stderr(errors), \
             patch.object(quantlab, "ibkr_gateway", gateway, create=True), \
             patch.dict(sys.modules, {"quantlab.ibkr_gateway":gateway}), self.assertRaises(SystemExit) as failed:
            exec(compile(installer.IBKR_SETUP_CODE, "installed-ibkr-setup", "exec"), {})
        self.assertEqual(failed.exception.code, 1)
        self.assertEqual(json.loads(output.getvalue()), {"status":"failed"})
        self.assertNotIn(SECRET, output.getvalue() + errors.getvalue())
        self.assertFalse(service.store.setting("ibkr_enabled"))
        self.assertEqual(service.store.credentials("ibkr_gateway"), before)

    def test_ibkr_helper_uses_installed_python_fixed_code_and_json_stdin(self):
        python, installed = self.root / "private app python", self.root / "version app"
        report = {"choice":"install","status":"installed","installed":True,"enabled":True,"managed":True,"credentials":SECRET}
        completed = subprocess.CompletedProcess([], 0, json.dumps(report).encode(), SECRET.encode())
        with patch.object(installer, "_run", return_value=completed) as run:
            result = installer.configure_ibkr(installed, python, self.state, "install")
        command, cwd, _ = run.call_args.args
        self.assertEqual(command, [str(python),"-E","-s","-X","utf8","-c",installer.IBKR_SETUP_CODE])
        self.assertEqual(cwd, installed)
        self.assertEqual(json.loads(run.call_args.kwargs["input_data"]), {"state_home":str(self.state),"choice":"install"})
        self.assertNotIn(SECRET, json.dumps(result))

    def test_ibkr_failure_returns_actionable_json_without_child_diagnostics_and_retains_app(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        arguments = ["--archive",str(self.archive),"--install-root",str(self.install_root),"--state-directory",str(self.state),"--ibkr","install","--no-launch","--no-shortcuts","--skip-solver"]
        failure = subprocess.CalledProcessError(1, [SECRET], output=SECRET, stderr=SECRET)
        with patch.object(installer,"ensure_environment",return_value=self.root / "app-python"), \
             patch.object(installer,"install_solver",return_value=False), \
             patch.object(installer,"_run",side_effect=failure), redirect_stdout(stdout), redirect_stderr(stderr):
            code = installer.main(arguments)
        self.assertEqual(code, 1)
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["ibkr"], {"choice":"install","status":"failed","installed":False})
        self.assertIn("state-folder", report["error"])
        self.assertIn("certificate verification", report["error"])
        self.assertNotIn(SECRET, stdout.getvalue() + stderr.getvalue())
        self.assertTrue((self.install_root / "app/1.2.3/QuantLab2.cmd").is_file())

    def test_ibkr_step_follows_environment_solver_and_config_import(self):
        config = self.root / "setup.json"; config.write_text("{}")
        self.args.api_config, self.args.ibkr = str(config), "install"
        order = []
        with patch.object(installer,"ensure_environment",side_effect=lambda *_:order.append("environment") or self.root / "app-python"), \
             patch.object(installer,"install_solver",side_effect=lambda *_:order.append("solver") or False), \
             patch.object(installer,"_run",side_effect=lambda *_args,**_kwargs:order.append("config")), \
             patch.object(installer,"configure_ibkr",side_effect=lambda *_:order.append("ibkr") or {"choice":"install","status":"installed","enabled":True}):
            result = installer.install(self.args)
        self.assertEqual(order, ["environment","solver","config","ibkr"])
        self.assertEqual(result["ibkr"]["status"], "installed")

    @unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "Windows PowerShell is required")
    def test_powershell_storage_default_matches_saved_preference_and_legacy_upgrade(self):
        folder=self.install_root/'app/1.2.10';folder.mkdir(parents=True)
        settings={'schema':'quantlab2.installed.v1','state_directory':str(self.state)}
        (folder/installer.SETTINGS).write_text(json.dumps(settings),encoding='utf-8')
        preference={'schema':'quantlab2.user-paths.v1','state_directory':str(self.root/'new home')}
        script=r'''$ErrorActionPreference='Stop'
$request=ConvertFrom-Json ([Console]::In.ReadToEnd())
$ast=[System.Management.Automation.Language.Parser]::ParseFile($request.script,[ref]$null,[ref]$null)
$function=$ast.FindAll({param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Get-InstallerStateDirectory'},$true)[0]
. ([scriptblock]::Create($function.Extent.Text))
@{selected=(Get-InstallerStateDirectory $request.root)}|ConvertTo-Json -Compress
'''
        def selected():
            result=subprocess.run([shutil.which('powershell.exe'),'-NoProfile','-Command',script],
                input=json.dumps({'script':str(Path(__file__).resolve().parents[1]/'Install-QuantLab2.ps1'),
                                  'root':str(self.install_root)}),capture_output=True,text=True,encoding='utf-8',timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            return Path(json.loads(result.stdout)['selected'])
        self.assertEqual(selected().resolve(),installer.default_state_directory(self.install_root).resolve())
        (self.install_root/installer.USER_PATHS).write_text(json.dumps(preference),encoding='utf-8')
        self.assertEqual(selected().resolve(),installer.default_state_directory(self.install_root).resolve())
        self.assertEqual(selected().resolve(),(self.root/'new home').resolve())
        self.assertFalse(self.state.exists())

    @unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "Windows PowerShell is required")
    def test_powershell_ibkr_preference_probe_handles_spaces_and_never_decrypts_keys(self):
        self.state = self.root / "state folder with spaces"
        self.seed_ibkr(False)
        script = r'''$ErrorActionPreference='Stop'
$request=ConvertFrom-Json ([Console]::In.ReadToEnd())
$ast=[System.Management.Automation.Language.Parser]::ParseFile($request.script,[ref]$null,[ref]$null)
foreach($name in @('ConvertTo-ProcessArgument','New-InstallerProcess','Get-InstallerIBKRChoice')) {
 $function=$ast.FindAll({param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name},$true)[0]
 . ([scriptblock]::Create($function.Extent.Text))
}
$result=Get-InstallerIBKRChoice $request.python $request.helper $request.state
$result|ConvertTo-Json -Compress
'''
        project = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which("powershell.exe"),"-NoProfile","-Command",script],
            input=json.dumps({"script":str(project/"Install-QuantLab2.ps1"),"python":sys.executable,
                              "helper":str(project/"scripts/install_user.py"),"state":str(self.state)}),
            capture_output=True,text=True,encoding="utf-8",timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        choice = json.loads(result.stdout)
        self.assertTrue(choice["existing"])
        self.assertFalse(choice["enabled"])
        self.assertTrue(choice["readable"])
        self.assertNotIn("tls_certificate_sha256",result.stdout)

    @unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "Windows PowerShell is required")
    def test_powershell_mutually_exclusive_ibkr_switches_fail_as_json_before_installing(self):
        script = Path(__file__).resolve().parents[1]/"Install-QuantLab2.ps1"
        result = subprocess.run([shutil.which("powershell.exe"),"-NoProfile","-File",str(script),
            "-Quiet","-InstallIBKR","-SkipIBKR"],capture_output=True,text=True,encoding="utf-8",timeout=30)
        self.assertEqual(result.returncode,1)
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertIn("not both",report["error"])

    @unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "Windows PowerShell is required")
    def test_powershell_helper_forwards_all_ibkr_modes_and_default_keep_without_installing(self):
        helper = self.root / "argument probe.py"
        helper.write_text("import json,sys;print(json.dumps({'arguments':sys.argv[1:]}))",encoding="utf-8")
        script = r'''$ErrorActionPreference='Stop'
$request=ConvertFrom-Json ([Console]::In.ReadToEnd())
$ast=[System.Management.Automation.Language.Parser]::ParseFile($request.script,[ref]$null,[ref]$null)
foreach($name in @('ConvertTo-ProcessArgument','New-InstallerProcess','Invoke-InstallerHelper')) {
 $function=$ast.FindAll({param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name},$true)[0]
 . ([scriptblock]::Create($function.Extent.Text))
}
$NoLaunch=$true;$NoShortcuts=$true;$reports=@()
foreach($mode in @('install','disabled','keep','default')) {
 if($mode -eq 'default'){$report=Invoke-InstallerHelper $request.python $request.helper 'release with spaces.zip' 'app root' 'state root' '' $false {param($line)}}
 else{$report=Invoke-InstallerHelper $request.python $request.helper 'release with spaces.zip' 'app root' 'state root' '' $false {param($line)} -IBKRMode $mode}
 if($report.ExitCode -ne 0){throw 'Argument probe failed'}
 $reports+=ConvertFrom-Json $report.Output
}
ConvertTo-Json -InputObject $reports -Depth 5 -Compress
'''
        project = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which("powershell.exe"),"-NoProfile","-Command",script],
            input=json.dumps({"script":str(project/"Install-QuantLab2.ps1"),"python":sys.executable,"helper":str(helper)}),
            capture_output=True,text=True,encoding="utf-8",timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        for mode,report in zip(("install","disabled","keep","keep"),json.loads(result.stdout)):
            arguments = report["arguments"]
            self.assertEqual(arguments[arguments.index("--ibkr")+1],mode)
            self.assertEqual(arguments[arguments.index("--archive")+1],"release with spaces.zip")
            self.assertIn("--no-launch",arguments)
            self.assertIn("--no-shortcuts",arguments)


if __name__ == "__main__":
    unittest.main()
