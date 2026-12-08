"""Docker policy, bounded-process and cleanup checks; live Docker is opt-in."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from quantlab import sandbox


IDENTITY = {"Id": "sha256:"+"a"*64, "RepoDigests": ["python@"+sandbox.IMAGE_DIGEST],
            "Os": "linux", "Architecture": "amd64"}


def output(stdout="", stderr="", returncode=0, timed_out=False, output_truncated=False):
    return {"stdout": stdout, "stderr": stderr, "returncode": returncode,
            "timed_out": timed_out, "output_truncated": output_truncated,
            "observed_output_bytes": len(stdout.encode())+len(stderr.encode()), "duration_seconds": .01}


class SandboxPolicyTests(unittest.TestCase):
    def invoke(self, *, attach=None, state=None, failure=None, cleanup_failure=False):
        commands = []
        paths = []
        def control(command, **_):
            commands.append(command)
            if command[1:3] == ["image", "inspect"]:
                return output(json.dumps(IDENTITY))
            if command[1] == "create":
                mount = command[command.index("--mount")+1]
                task = Path(mount.split("source=", 1)[1].split(",target=", 1)[0])
                paths.append(task)
                self.assertEqual(json.loads((task/"input.json").read_text()), {"value": 4})
                self.assertEqual((task/"script.py").read_text(), "print(4)")
                self.assertEqual({p.name for p in task.iterdir()}, {"script.py", "input.json"})
                if failure:
                    raise sandbox.SandboxUnavailable(failure)
                return output("container-id")
            if command[1] == "inspect":
                return output(json.dumps(state or {"Running": False, "ExitCode": 0, "OOMKilled": False}))
            if command[1] == "rm":
                if cleanup_failure:
                    raise sandbox.SandboxUnavailable("daemon unavailable")
                return output("container-id")
            raise AssertionError(command)
        with patch.object(sandbox.shutil, "which", return_value="docker"), \
             patch.object(sandbox, "_control", side_effect=control), \
             patch.object(sandbox, "_bounded_process", return_value=attach or output("4\n")) as runner:
            result = sandbox.run_script("print(4)", {"value": 4}, timeout_seconds=2)
        self.assertTrue(all(not p.exists() for p in paths))
        return result, commands, runner

    def test_command_pins_inspected_image_and_all_resource_boundaries(self):
        result, commands, runner = self.invoke()
        create = next(c for c in commands if c[1] == "create")
        expected = {"--network": "none", "--user": "65534:65534", "--cap-drop": "ALL",
                    "--security-opt": "no-new-privileges:true", "--pids-limit": "64",
                    "--memory": "256m", "--memory-swap": "256m", "--cpus": "1",
                    "--ulimit": "nofile=128:128", "--ipc": "none", "--log-driver": "none"}
        for flag, value in expected.items():
            self.assertEqual(create[create.index(flag)+1], value)
        for flag in ("--read-only", "--pull=never"):
            self.assertIn(flag, create)
        self.assertEqual(create.count("--mount"), 1)
        self.assertTrue(create[create.index("--mount")+1].endswith(",target=/task,readonly"))
        self.assertEqual(create[create.index("--tmpfs")+1], "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777")
        self.assertEqual(create[-5:], [IDENTITY["Id"], "-I", "-B", "-u", "/task/script.py"])
        self.assertEqual(result["image"]["image_id"], IDENTITY["Id"])
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["cleanup_complete"])
        self.assertEqual(runner.call_args.args[1], 2)
        self.assertEqual(commands[-1][1:3], ["rm", "--force"])

    def test_receipt_contains_hashes_and_redacts_temporary_mount(self):
        result, commands, _ = self.invoke()
        self.assertEqual(len(result["script_sha256"]), 64)
        self.assertEqual(len(result["input_sha256"]), 64)
        self.assertEqual(result["stdout"], "4\n")
        self.assertFalse(result["resource_policy"]["host_fallback"])
        self.assertNotIn("print(4)", json.dumps(result))
        create = next(c for c in commands if c[1] == "create")
        self.assertNotIn(create[create.index("--mount")+1], result["command"])
        self.assertIn("type=bind,source=<task-directory>,target=/task,readonly", result["command"])

    def test_timeout_and_output_limit_always_force_cleanup(self):
        for field, expected in (("timed_out", "timeout"), ("output_truncated", "output_limit")):
            with self.subTest(field=field):
                attach = output(**{field: True})
                result, commands, _ = self.invoke(attach=attach)
                self.assertEqual(result["status"], expected)
                self.assertIsNone(result["exit_code"])
                self.assertTrue(result["cleanup_complete"])
                self.assertFalse(any(c[1] == "inspect" for c in commands))

    def test_container_exit_code_and_oom_are_independent_of_attach_success(self):
        result, _, _ = self.invoke(state={"Running": False, "ExitCode": 23, "OOMKilled": False})
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["exit_code"], 23)
        result, _, _ = self.invoke(state={"Running": False, "ExitCode": 137, "OOMKilled": True})
        self.assertTrue(result["oom_killed"])
        self.assertEqual(result["status"], "failed")
        result, _, _ = self.invoke(attach=output(returncode=1))
        self.assertEqual(result["status"], "infrastructure_error")

    def test_partial_create_failure_still_attempts_forced_cleanup(self):
        result, commands, runner = self.invoke(failure="create failed after allocation")
        self.assertEqual(result["status"], "infrastructure_error")
        self.assertIn("create failed", result["infrastructure_error"])
        self.assertEqual(commands[-1][1:3], ["rm", "--force"])
        self.assertTrue(result["cleanup_complete"])
        runner.assert_not_called()

    def test_cleanup_failure_is_explicit_and_never_reports_success(self):
        result, _, _ = self.invoke(cleanup_failure=True)
        self.assertEqual(result["status"], "cleanup_failed")
        self.assertFalse(result["cleanup_complete"])
        self.assertIn("daemon unavailable", result["cleanup_error"])

    def test_running_container_state_is_not_a_completed_success(self):
        result, _, _ = self.invoke(state={"Running": True, "ExitCode": 0})
        self.assertEqual(result["status"], "infrastructure_error")
        self.assertTrue(result["cleanup_complete"])

    def test_script_input_timeout_validation_precedes_docker(self):
        cases = [(None, None, 1), ("", None, 1), ("x"*65537, None, 1),
                 ("pass", "x"*(1024*1024), 1), ("pass", float("nan"), 1),
                 ("pass", object(), 1), ("pass", None, 0), ("pass", None, 31),
                 ("pass", None, float("nan")), ("pass", None, True)]
        with patch.object(sandbox.shutil, "which") as finder:
            for script, inputs, timeout in cases:
                with self.subTest(script_type=type(script), timeout=timeout), self.assertRaises(ValueError):
                    sandbox.run_script(script, inputs, timeout)
            finder.assert_not_called()

    def test_utf8_script_limit_is_bytes(self):
        with self.assertRaises(ValueError), patch.object(sandbox.shutil, "which") as finder:
            sandbox.run_script("é"*32769)
        finder.assert_not_called()

    def test_missing_docker_has_no_host_execution_fallback(self):
        with patch.object(sandbox.shutil, "which", return_value=None), \
             patch.object(sandbox.subprocess, "Popen") as process, \
             self.assertRaisesRegex(sandbox.SandboxUnavailable, "never run on the host"):
            sandbox.run_script("print(1)")
        process.assert_not_called()

    def test_wrong_or_nonlinux_image_is_rejected_before_execution(self):
        variants = [IDENTITY | {"RepoDigests": []}, IDENTITY | {"Os": "windows"},
                    IDENTITY | {"Id": "latest"}]
        for identity in variants:
            with self.subTest(identity=identity), \
                 patch.object(sandbox, "_control", return_value=output(json.dumps(identity))), \
                 self.assertRaises(sandbox.SandboxUnavailable):
                sandbox._image_identity("docker")

    def test_local_tag_lookup_requires_exact_pinned_digest_and_uses_image_id(self):
        missing = sandbox.SandboxUnavailable("combined tag/digest lookup unavailable")
        with patch.object(sandbox, "_control", side_effect=[missing, output(json.dumps(IDENTITY))]) as control:
            identity = sandbox._image_identity("docker")
        self.assertEqual(control.call_args_list[0].args[0][-1], sandbox.IMAGE)
        self.assertEqual(control.call_args_list[1].args[0][-1], sandbox.LOCAL_IMAGE_TAG)
        self.assertEqual(identity["lookup_reference"], sandbox.LOCAL_IMAGE_TAG)
        self.assertEqual(identity["image_id"], IDENTITY["Id"])
        wrong = IDENTITY | {"RepoDigests": ["python@sha256:"+"b"*64]}
        with patch.object(sandbox, "_control", side_effect=[missing, output(json.dumps(wrong))]), \
             self.assertRaisesRegex(sandbox.SandboxUnavailable, "does not match"):
            sandbox._image_identity("docker")

    def test_wrong_resolved_pinned_reference_does_not_try_tag(self):
        wrong = IDENTITY | {"RepoDigests": []}
        with patch.object(sandbox, "_control", return_value=output(json.dumps(wrong))) as control, \
             self.assertRaises(sandbox.SandboxUnavailable):
            sandbox._image_identity("docker")
        self.assertEqual(control.call_count, 1)

    def test_control_command_failure_or_unbounded_output_is_unavailable(self):
        for result in (output(returncode=1), output(timed_out=True), output(output_truncated=True)):
            with patch.object(sandbox, "_bounded_process", return_value=result), self.assertRaises(sandbox.SandboxUnavailable):
                sandbox._control(["docker", "image", "inspect"])


class BoundedProcessTests(unittest.TestCase):
    def test_stdout_and_stderr_are_drained_without_deadlock(self):
        command = [sys.executable, "-c", "import sys; print('OUT'); print('ERR', file=sys.stderr)"]
        result = sandbox._bounded_process(command, 2)
        self.assertEqual(result["stdout"].strip(), "OUT")
        self.assertEqual(result["stderr"].strip(), "ERR")
        self.assertFalse(result["timed_out"])
        self.assertFalse(result["output_truncated"])

    def test_excess_output_is_bounded(self):
        command = [sys.executable, "-c", "import sys; sys.stdout.write('x'*1000000)"]
        result = sandbox._bounded_process(command, 2, limit=1000)
        self.assertTrue(result["output_truncated"])
        self.assertLessEqual(len(result["stdout"].encode())+len(result["stderr"].encode()), 1000)

    def test_timeout_kills_the_attach_client(self):
        command = [sys.executable, "-c", "import time; time.sleep(10)"]
        result = sandbox._bounded_process(command, .1)
        self.assertTrue(result["timed_out"])
        self.assertLess(result["duration_seconds"], 3)


@unittest.skipUnless(os.environ.get("QUANTLAB_DOCKER_TEST") == "1", "Opt-in live Docker test")
class DockerSandboxIntegrationTests(unittest.TestCase):
    def test_json_input_nonroot_readonly_network_and_tmpfs(self):
        script = """import json, os, socket
from pathlib import Path
assert os.getuid() == 65534
assert json.loads(Path('/task/input.json').read_text()) == {'number': 9}
try:
    Path('/task/denied').write_text('x')
    raise AssertionError('task mount writable')
except OSError:
    pass
try:
    Path('/denied').write_text('x')
    raise AssertionError('root writable')
except OSError:
    pass
Path('/tmp/allowed').write_text('yes')
try:
    socket.create_connection(('1.1.1.1', 443), timeout=.2)
    raise AssertionError('external network reachable')
except OSError:
    pass
print(json.dumps({'result': 81, 'uid': os.getuid()}))
"""
        receipt = sandbox.run_script(script, {"number": 9}, 5)
        self.assertEqual(receipt["status"], "succeeded", receipt)
        self.assertTrue(receipt["cleanup_complete"])
        self.assertEqual(json.loads(receipt["stdout"]), {"result": 81, "uid": 65534})

    def test_live_timeout_output_limit_and_exit_code(self):
        cases = [("while True: pass", .2, "timeout"),
                 ("print('x'*1000000)", 5, "output_limit"),
                 ("raise SystemExit(17)", 5, "failed")]
        for script, timeout, status in cases:
            with self.subTest(status=status):
                receipt = sandbox.run_script(script, timeout_seconds=timeout)
                self.assertEqual(receipt["status"], status, receipt)
                self.assertTrue(receipt["cleanup_complete"])
                if status == "failed":
                    self.assertEqual(receipt["exit_code"], 17)


if __name__ == "__main__":
    unittest.main()
