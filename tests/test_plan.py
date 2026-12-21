from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from host import Check, exit_status, inspect_host
from omnichat import (
    DATABASE, ENVIRONMENT, PROJECT, UNIT, UNIT_PATH, InvalidSelection, parse_machine, preview_files,
)
import setup


REPO = Path(__file__).resolve().parents[1]
EXAMPLE = (REPO / "examples/omni-chat.json").read_text()


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE)
        self.service = self.data["services"]["omni-chat"]

    def parse(self):
        return parse_machine(json.dumps(self.data))

    def test_example_and_defaults(self):
        del self.data["package_mode"]
        chat = self.parse()
        self.assertEqual((chat.port, chat.package_mode, chat.features), (8016, "check", ()))
        self.assertTrue(chat.loopback)
        self.assertEqual(chat, parse_machine(EXAMPLE))

    def test_terminal_uses_same_schema(self):
        with patch("sys.stdin.isatty", return_value=True), redirect_stdout(io.StringIO()):
            with patch("builtins.input", side_effect=["", "", "", "my-local-model", ""]):
                self.assertEqual(setup.interactive(), self.parse())
            with patch("builtins.input", side_effect=["", "", "http://example.org", "model", ""]):
                with self.assertRaises(InvalidSelection):
                    setup.interactive()

    def test_no_selection_skips_inspection(self):
        self.data["services"] = {}
        with patch("setup.inspect_host") as inspect, redirect_stdout(io.StringIO()):
            self.assertEqual(setup.plan(self.parse(), True), 0)
            inspect.assert_not_called()

    def test_strict_schema(self):
        for raw in (
            "[]", "{", '{"schema_version":1,"services":{},"services":{}}',
            EXAMPLE.replace('"voice": false', '"voice": true, "voice": false'),
            EXAMPLE.replace('"schema_version": 1', '"schema_version": true'),
            EXAMPLE.replace('"check"', '"auto"'), EXAMPLE.replace('"omni-chat"', '"other"'),
            EXAMPLE.replace('"voice": false,', ''), EXAMPLE.replace('"voice": false', '"voice": 0'),
            EXAMPLE.replace('"features":', '"extra": {}, "features":'),
            EXAMPLE.replace('"llm-pool"', '"unknown"'),
            EXAMPLE.replace('"port"', '"command": "ignored", "port"'),
        ):
            with self.subTest(raw=raw), self.assertRaises(InvalidSelection):
                parse_machine(raw)

    def test_model_and_port_cannot_change_unit_or_environment(self):
        for value in (True, "8016", 0, 100, -1, 65536, 8016.0, 8011):
            self.service["port"] = value
            with self.subTest(port=value), self.assertRaises(InvalidSelection):
                self.parse()
        self.service["port"] = 8016
        for model in (None, {}, "x\nPATH=bad", "foo%u", "foo$", "foo ", '"x"', "a" * 257):
            self.service["model"] = model
            with self.subTest(model=model), self.assertRaises(InvalidSelection):
                self.parse()

    def test_endpoint_rules(self):
        for endpoint in ("http://[::1]:8011", "https://10.2.3.4:8443", "http://[fd00::1]:80/"):
            self.data["endpoints"]["llm-pool"] = endpoint
            self.assertEqual(self.parse().pool, endpoint.rstrip("/"))
        for endpoint in (
            "http://1.1.1.1:8080", "http://169.254.169.254:80", "https://example.com:443",
            "http://127.0.0.1:0", "http://127.0.0.1:65536", "ftp://127.0.0.1:80",
            "http://user:pass@127.0.0.1:8011", "http://127.0.0.1:8011/?token=x", "http://[::1",
            "http://127.0.0.1:80\n", "http://127.0.0.1:80/path", "http://[::1]abc:80",
        ):
            self.data["endpoints"]["llm-pool"] = endpoint
            with self.subTest(endpoint=endpoint), self.assertRaises(InvalidSelection):
                self.parse()

    def test_temporary_chat_rejects_non_loopback(self):
        self.service["features"]["temporary_chat"] = True
        self.data["endpoints"]["llm-pool"] = "http://192.168.10.2:8011"
        with self.assertRaises(InvalidSelection):
            self.parse()

    def test_no_preview_with_missing_inputs_or_unsupported_features(self):
        del self.service["model"]
        del self.data["endpoints"]
        self.service["features"]["voice"] = True
        output = io.StringIO()
        with patch("setup.inspect_host", return_value=[]), redirect_stdout(output):
            self.assertEqual(setup.plan(self.parse(), True), 4)
        for word in ("model ID", "endpoint", "ASR Pool"):
            self.assertIn(word, output.getvalue())
        self.assertNotIn("ExecStart", output.getvalue())

    def test_preview_uses_matching_ports_and_state(self):
        self.assertEqual(set(preview_files(self.parse())), {ENVIRONMENT, UNIT_PATH})
        self.service["port"] = 18016
        files = preview_files(self.parse())
        self.assertEqual(json.loads(files[PROJECT + "/config/local.json"]), {"loopback_port": 18016})
        self.assertIn("--host 127.0.0.1 --port 18016 --no-proxy-headers", files[UNIT_PATH])
        self.assertIn(f"EnvironmentFile={ENVIRONMENT}\n", files[UNIT_PATH])
        self.assertIn(f"OMNICHAT_CHAT_DB={DATABASE}\n", files[ENVIRONMENT])
        for setting in ("User=omni-chat", "Group=omni-chat", "ProtectHome=yes", "ProtectSystem=strict",
                        "StateDirectory=omni-chat", "NoNewPrivileges=yes", "PrivateTmp=yes", "UMask=0077"):
            self.assertIn(setting + "\n", files[UNIT_PATH])

    @unittest.skipUnless(shutil.which("systemd-analyze"), "requires systemd-analyze")
    def test_systemd_accepts_unit_in_isolated_directory(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            unit = root / UNIT_PATH.lstrip("/")
            unit.parent.mkdir(parents=True)
            executable = root / PROJECT.lstrip("/") / ".venv/bin/python"
            executable.parent.mkdir(parents=True)
            executable.touch(mode=0o755)
            unit.write_text(preview_files(self.parse())[UNIT_PATH])
            for target in ("sysinit", "basic", "shutdown", "multi-user"):
                (unit.parent / f"{target}.target").write_text(
                    "[Unit]\nDescription=Test target\nDefaultDependencies=no\n")
            result = subprocess.run(["systemd-analyze", "verify", "--root=" + directory, UNIT],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")


class CommandTests(unittest.TestCase):
    def test_reject_bad_files_without_echoing_input(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "machine.json"
            for data in (b"\xff", b"secret" * 15000, b'{"a":"secret"}',
                         EXAMPLE.replace("127.0.0.1:8011", "secret@127.0.0.1:8011").encode()):
                with self.subTest(data_size=len(data)):
                    path.write_bytes(data)
                    result = subprocess.run([REPO / "setup.py", "plan", "--machine", path],
                                            capture_output=True, timeout=5)
                    self.assertEqual(result.returncode, 2)
                    self.assertNotIn(b"secret", result.stderr + result.stdout)
                    self.assertNotIn(b"Traceback", result.stderr)

    def test_refuse_nonregular_machine_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "pipe"
            os.mkfifo(path)
            with self.assertRaises(InvalidSelection):
                setup.read_machine(path)

    def test_missing_machine_without_terminal(self):
        with patch("sys.stdin.isatty", return_value=False), self.assertRaises(InvalidSelection):
            setup.interactive()

    def test_valid_plan_does_not_write_or_open_sockets(self):
        # The audit hook is process-wide. Keep it confined to this test child.
        code = """
import os, sys
import setup

def audit(event, args):
    if event == 'open':
        if args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            raise AssertionError('unexpected write')
    if event.startswith(('socket.', 'subprocess.')) or event in (
        'os.remove', 'os.rename', 'os.mkdir', 'os.chmod', 'os.symlink', 'os.system', 'os.exec'
    ):
        raise AssertionError(event)

sys.addaudithook(audit)
selection = setup.parse_machine(setup.read_machine('examples/omni-chat.json'))
setup.plan(selection, True)
"""
        result = subprocess.run([sys.executable, "-EBS", "-c", code], cwd=REPO,
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No changes made.", result.stdout)


class HostTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.addCleanup(os.umask, os.umask(0o022))
        self.chat = parse_machine(EXAMPLE)
        owner = patch("host.SYSTEM_UID", os.getuid())
        owner.start()
        self.addCleanup(owner.stop)
        self.write("etc/os-release", 'ID=ubuntu\nVERSION_ID="24.04"\n')
        self.write("etc/passwd", "")
        self.write("etc/group", "")
        self.write("var/lib/dpkg/status", "Package: git\nStatus: install ok installed\n\n"
                   "Package: python3-venv\nStatus: hold ok installed\n")
        self.write("proc/net/tcp", "sl local_address inode\n")

    def write(self, name, data):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(data)
        return file

    def status(self):
        return exit_status(inspect_host(self.chat, self.root))

    def listener(self, address="0100007F", table="tcp"):
        self.write("proc/net/" + table, "sl local_address inode\n"
                   f"0: {address}:1F50 00000000:0000 0A 0 0 0 {os.getuid()} 0 321\n")

    def test_fresh_machine_and_incomplete_inspection(self):
        self.assertEqual(self.status(), 0)
        self.write("etc/os-release", 'ID=ubuntu\nVERSION_ID="22.04"\n')
        self.assertEqual(self.status(), 4)
        self.write("proc/net/tcp", "malformed")
        self.assertEqual(self.status(), 2)

    def test_only_matched_user_service_is_cutover(self):
        self.listener()
        uid = os.getuid()
        self.write("proc/123/cgroup", f"0::/user.slice/user-{uid}.slice/user@{uid}.service/"
                   "app.slice/omni-chat-8016.service\n")
        self.assertEqual(self.status(), 2)
        fd = self.root / "proc/123/fd/7"
        fd.parent.mkdir()
        fd.symlink_to("socket:[321]")
        self.assertEqual(self.status(), 3)
        self.write("proc/123/cgroup", "0::/system.slice/other.service\n")
        self.assertEqual(self.status(), 2)

    def test_wildcards_and_unrelated_addresses(self):
        self.listener("0200007F")
        self.assertEqual(self.status(), 0)
        self.listener("0" * 32, "tcp6")
        self.assertEqual(self.status(), 2)
        self.listener("00000000")
        self.assertEqual(self.status(), 2)

    def test_existing_paths_are_preserved(self):
        for path in ("etc/omni-chat", "var/lib/omni-chat", "srv/projects/omni-chat"):
            with self.subTest(path=path):
                file = self.write(path + "/example", "do not change")
                self.assertEqual(self.status(), 1)
                self.assertEqual(file.read_text(), "do not change")
                file.unlink()
                file.parent.rmdir()
        (self.root / "srv/projects").rmdir()
        (self.root / "srv/projects").symlink_to(self.root / "missing")
        self.assertEqual(self.status(), 1)

    def test_writable_system_parent_is_not_a_clean_machine(self):
        (self.root / "etc").chmod(0o775)
        self.assertEqual(self.status(), 1)

    def test_conflicting_account_or_group(self):
        for name in ("etc/passwd", "etc/group"):
            self.write(name, "omni-chat:x:123:\n")
            self.assertEqual(self.status(), 1)
            self.write(name, "")

    def test_system_units_dropins_masks_and_activation(self):
        for path in (
            "etc/systemd/system/omni-chat.service", "run/systemd/system/omni-.service.d/override.conf",
            "usr/lib/systemd/system/omni-chat.socket", "etc/systemd/system/omni-chat.service.d/local.conf",
            "etc/systemd/system/multi-user.target.wants/omni-chat.service",
        ):
            with self.subTest(path=path):
                target = self.write(path, "")
                self.assertEqual(self.status(), 1)
                target.unlink()
                target.parent.rmdir()
        (self.root / "etc/systemd/system/omni-chat.service").symlink_to("/dev/null")
        self.assertEqual(self.status(), 1)

    def test_fresh_does_not_assume_a_different_port_means_a_clean_machine(self):
        chat = parse_machine(EXAMPLE.replace('"check"', '"fresh"').replace("8016", "18016"))
        self.write("var/lib/dpkg/status", "Package: git\nStatus: install ok installed\n")
        self.write("proc/123/cgroup", "0::/user.slice/user-1000.slice/user@1000.service/"
                   "app.slice/omni-chat-8016.service\n")
        checks = inspect_host(chat, self.root)
        self.assertIn("Use check only", str(checks))
        self.assertNotIn("add-only", str(checks))
        self.assertEqual(exit_status(checks), 4)

    def test_package_policy_and_status_precedence(self):
        self.write("var/lib/dpkg/status", "Package: git\nStatus: install ok installed\n")
        self.assertEqual(self.status(), 4)
        self.chat = parse_machine(EXAMPLE.replace('"check"', '"fresh"'))
        self.assertIn("add-only", str(inspect_host(self.chat, self.root)))
        self.listener()
        self.assertIn("separate package maintenance", str(inspect_host(self.chat, self.root)))
        checks = [Check("test", "", code) for code in (3, 4, 2, 1)]
        for expected in (1, 2, 4, 3):
            self.assertEqual(exit_status(checks), expected)
            checks.pop()


if __name__ == "__main__":
    unittest.main()
