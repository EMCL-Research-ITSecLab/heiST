"""Exercise offline runtime staging, verification, activation and failed installs."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from heist import web_runtime
from heist.runtime_bundle import digest
from tests.test_runtime_bundle import COMMIT, SOURCES, bundle, wheel


class WebRuntimeInstallationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.root = self.directory / 'web'
        self.data = bundle()
        self.artifact = digest(self.data)
        self.destination = self.root / 'versions' / COMMIT
        self.commands = []

    def fixture_venv(self, arguments, **options):
        self.commands.append((arguments, options))
        if '-m' in arguments and 'venv' in arguments:
            venv = Path(arguments[-1])
            (venv / 'bin').mkdir(parents=True)
            (venv / 'bin' / 'python').symlink_to(sys.executable)
            (venv / 'bin' / 'console').write_text('#!' + str(venv / 'bin' / 'python') + '\n')
            (venv / 'bin' / 'binary').write_bytes(b'\x00' + str(venv).encode())
            (venv / 'pyvenv.cfg').write_text('command = fixture -m venv ' + str(venv))
            cache = venv / '__pycache__'
            cache.mkdir()
            (cache / 'fixture.pyc').write_bytes(b'interpreter cache')
        return subprocess.CompletedProcess(arguments, 0)

    def test_installs_offline_and_activates_only_on_explicit_request(self):
        with patch.object(web_runtime.subprocess, 'run', side_effect=self.fixture_venv):
            installation = web_runtime.install(self.data, self.root, COMMIT, self.artifact)
            self.assertFalse((self.root / 'current').exists())
            self.assertEqual(web_runtime.install(self.data, self.root, COMMIT, self.artifact), installation)
        self.assertEqual(len(self.commands), 4)
        build_stage = Path(self.commands[0][0][-1]).parent
        pip = self.commands[1][0]
        self.assertIn('--no-index', pip)
        self.assertIn('--require-hashes', pip)
        self.assertIn('--no-deps', pip)
        for _, options in self.commands:
            self.assertEqual(options['env']['PIP_CONFIG_FILE'], '/dev/null')
            self.assertTrue(options['check'])
        self.assertEqual((self.destination / 'venv/bin/console').read_text(),
                         '#!' + str(self.destination / 'venv/bin/python') + '\n')
        self.assertIn(str(self.destination), (self.destination / 'venv/pyvenv.cfg').read_text())
        self.assertEqual((self.destination / 'venv/bin/binary').read_bytes(),
                         b'\x00' + str(build_stage / 'venv').encode())
        self.assertIn('venv/bin/python', installation['inventory']['links'])
        self.assertNotIn('installation.json', installation['inventory']['files'])
        self.assertFalse(any('__pycache__' in name for name in installation['inventory']['files']))
        self.assertEqual(stat.S_IMODE((self.destination / 'requirements-hashed.txt').stat().st_mode), 0o644)

        activation = web_runtime.activate(self.root, COMMIT, self.artifact)
        self.assertEqual(activation, {'source_commit': COMMIT, 'artifact_sha256': self.artifact})
        self.assertEqual((self.root / 'current').resolve(), self.destination)
        (self.destination / 'venv/bin/python').unlink()
        (self.destination / 'venv/bin/python').symlink_to(self.directory / 'changed-python')
        with self.assertRaisesRegex(ValueError, 'runtime files changed'):
            web_runtime.verify(self.destination, COMMIT, self.artifact)

    def test_failed_install_keeps_prior_activation_and_removes_staging_bytes(self):
        old = self.root / 'versions' / ('b' * 40)
        old.mkdir(parents=True)
        (self.root / 'current').symlink_to(old)

        def fail_after_venv(arguments, **options):
            if '--no-index' in arguments:
                raise subprocess.CalledProcessError(1, arguments)
            return self.fixture_venv(arguments, **options)

        with patch.object(web_runtime.subprocess, 'run', side_effect=fail_after_venv):
            with self.assertRaises(subprocess.CalledProcessError):
                web_runtime.install(self.data, self.root, COMMIT, self.artifact)
        self.assertEqual(list((self.root / 'versions').iterdir()), [old])
        self.assertEqual((self.root / 'current').resolve(), old)

    def test_install_requires_matching_manifest_and_supported_python_before_staging(self):
        with patch.object(web_runtime.subprocess, 'run') as command:
            for artifact in (None, 'b' * 64):
                with self.subTest(artifact=artifact), self.assertRaisesRegex(ValueError, 'artifact checksum'):
                    web_runtime.install(self.data, self.root, COMMIT, artifact)
            for name, value in (('system', 'Darwin'), ('machine', 'aarch64')):
                with self.subTest(name=name), patch.object(web_runtime.platform, name, return_value=value):
                    with self.assertRaisesRegex(ValueError, 'CPython 3.12'):
                        web_runtime.install(self.data, self.root, COMMIT, self.artifact)
            command.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_runtime_directory_and_activation_require_a_managed_target(self):
        outside = self.directory / 'outside'
        outside.mkdir()
        link = self.directory / 'link'
        link.symlink_to(outside, target_is_directory=True)
        for target in (link, link / 'child', outside / '..' / 'escape'):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, 'symlinks'):
                web_runtime.assert_directory(target)
        with self.assertRaisesRegex(ValueError, 'symlinks'):
            web_runtime.verify(link / 'child', COMMIT)
        outside.chmod(0o777)
        with self.assertRaisesRegex(ValueError, 'owned by its installer'):
            web_runtime.assert_directory(outside)
        self.destination.mkdir(parents=True)
        (self.destination / 'installation.json').write_text(json.dumps({
            'source_commit': COMMIT, 'artifact_sha256': self.artifact, 'inventory': {'files': {}, 'links': {}},
        }))
        with self.assertRaisesRegex(ValueError, 'revision or artifact'):
            web_runtime.verify(self.destination, COMMIT, 'b' * 64)
        current = self.root / 'current'
        current.write_text('operator file')
        with self.assertRaisesRegex(ValueError, 'installer-managed symlink'):
            web_runtime.activate(self.root, COMMIT, self.artifact)
        self.assertEqual(current.read_text(), 'operator file')

    def test_internal_stage_installs_the_approved_wheel_and_never_switches_after_corruption(self):
        prior = self.root / 'versions' / ('b' * 40)
        prior.mkdir(parents=True)
        current = self.root / 'current'
        current.symlink_to(prior)
        with self.assertRaisesRegex(ValueError, 'artifact checksum'):
            web_runtime.install_internal(self.data, self.root, COMMIT, 'b' * 64)
        self.assertEqual(current.resolve(), prior)
        self.assertEqual(web_runtime.install_internal(self.data, self.root, COMMIT, self.artifact),
                         {'source_commit': COMMIT, 'artifact_sha256': self.artifact})
        self.assertEqual(current.resolve(), self.destination)
        metadata = self.destination / 'metadata.json'
        receipt = json.loads(metadata.read_text())
        self.assertEqual(receipt['source_files'], {name: digest(body) for name, body in SOURCES.items()})
        installed = self.destination / 'gunicorn.whl'
        self.assertEqual(installed.read_bytes(), wheel())
        self.assertEqual(stat.S_IMODE(installed.stat().st_mode), 0o600)
        web_runtime.install_internal(self.data, self.root, COMMIT, self.artifact)
        current.unlink()
        current.symlink_to(prior)
        for path in (metadata, installed):
            original = path.read_bytes()
            path.write_bytes(b'{}')
            with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, 'runtime differs'):
                web_runtime.install_internal(self.data, self.root, COMMIT, self.artifact)
            self.assertEqual(current.resolve(), prior)
            path.write_bytes(original)

    def test_cli_accepts_the_bundle_from_a_file_or_bounded_stdin(self):
        bundle_path = self.directory / 'runtime.tar.gz'
        bundle_path.write_bytes(self.data)
        argv = ['install', '--root', str(self.root), '--commit', COMMIT, '--sha256', self.artifact]
        receipt = {'source_commit': COMMIT, 'artifact_sha256': self.artifact}
        stdin = Mock(buffer=io.BytesIO(self.data))
        with (
            patch.object(web_runtime, 'install', return_value=receipt) as install,
            patch.object(sys, 'stdin', stdin),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(web_runtime.main([*argv, '--bundle', str(bundle_path)]), 0)
            self.assertEqual(web_runtime.main(argv), 0)
        self.assertEqual([call.args for call in install.call_args_list],
                         [(self.data, self.root, COMMIT, self.artifact)] * 2)
        self.assertEqual([json.loads(line) for line in output.getvalue().splitlines()], [receipt, receipt])

    def test_cli_verify_and_activate_confirm_the_exact_installed_revision(self):
        self.destination.mkdir(parents=True)
        receipt = {'source_commit': COMMIT, 'artifact_sha256': self.artifact,
                   'inventory': {'files': {}, 'links': {}}}
        (self.destination / 'installation.json').write_text(json.dumps(receipt))
        options = ['--root', str(self.root), '--commit', COMMIT, '--sha256', self.artifact]
        for action in ('verify', 'activate'):
            with self.subTest(action=action):
                result = subprocess.run(
                    [sys.executable, '-m', 'heist.web_runtime', action, *options],
                    check=True, capture_output=True, timeout=10,
                )
                self.assertEqual(json.loads(result.stdout), {key: receipt[key] for key in ('source_commit', 'artifact_sha256')})
        self.assertEqual((self.root / 'current').resolve(), self.destination)
