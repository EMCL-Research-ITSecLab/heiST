"""Render shipped Vector files and verify what the installer actually invokes."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from heist.monitoring import setup_network_monitoring
from heist.monitoring.vector import configure_vector as vector


TEMPLATES = Path(vector.__file__).parent / 'config'
FIXTURE = '''[sinks.other.auth]
user = "other"
password = "unrelated"

[sinks.clickhouse.auth] # ClickHouse credentials
  user = "default" # Preserve the inline comment
  password = "old"

[sinks.clickhouse.tls]
ca_file = "/old.pem"
verify_certificate = true
'''


class VectorConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / 'source'
        self.source.mkdir()
        self.destination = self.root / 'installed' / 'config'
        self.ca = self.root / 'fullchain.pem'
        self.ca.write_text('fixture')
        self.password = 'fixture "quoted" \\ pass\nline😀\x7f'

    def test_all_shipped_configs_round_trip_with_scoped_escaped_credentials(self):
        for source in sorted(TEMPLATES.glob('*.toml')):
            with self.subTest(source=source.name):
                original = tomllib.loads(source.read_text())
                self.assertEqual(original['sinks']['clickhouse']['compression'], 'zstd')
                updated = tomllib.loads(vector.render(source.read_text(), self.ca, 'collector', self.password))
                original['sinks']['clickhouse']['auth'].update(user='collector', password=self.password)
                original['sinks']['clickhouse']['tls']['ca_file'] = str(self.ca)
                self.assertEqual(updated, original)

    def test_renderer_preserves_other_sinks_and_unrelated_toml(self):
        content = vector.render(FIXTURE, self.ca, 'collector', self.password)
        self.assertIn('  user = "collector" # Preserve the inline comment', content)
        self.assertEqual(tomllib.loads(content)['sinks']['other']['auth']['password'], 'unrelated')
        self.assertIsNone(vector.render('[sources.fixture]\ntype = "file"\n', self.ca, 'collector', self.password))

    def test_renderer_refuses_missing_or_unsupported_assignments(self):
        for fixture, message in (
            (FIXTURE.replace('  password = "old"\n', ''), 'Incomplete ClickHouse auth table'),
            (FIXTURE.replace('[sinks.clickhouse.tls]', '[sinks.clickhouse."tls"]'), 'Incomplete ClickHouse tls table'),
            (FIXTURE.replace('"old"', "'old'"), 'Unsupported layout'),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                vector.render(fixture, self.ca, 'collector', self.password)

    def test_invalid_missing_or_relative_ca_is_rejected(self):
        for path, error in (
            (self.root / 'missing.pem', 'absolute path'),
            (Path('relative.pem'), 'absolute path'),
            (self.root, 'absolute path'),
            (self.ca, 'Unable to load'),
        ):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, error):
                vector.validate_ca_file(path)

    def test_system_ca_bundle_is_accepted(self):
        bundle = ssl.get_default_verify_paths().cafile
        if bundle is None:
            self.skipTest('System CA bundle unavailable')
        vector.validate_ca_file(Path(bundle))

    def test_install_writes_only_managed_files_with_mode_0600(self):
        source = self.source / 'nested'
        source.mkdir()
        (source / 'vector.toml').write_text(FIXTURE)
        (source / 'unrelated.toml').write_text('data_dir = "/var/lib/vector"\n')
        (source / 'notes.txt').write_text('notes')
        with patch.object(vector, 'validate_ca_file') as validate:
            count = vector.process_directory(self.destination, self.ca, 'collector', self.password, source=self.source)
            validate.assert_called_once_with(self.ca)
            self.assertEqual(count, 1)
            vector.process_directory(self.destination, self.ca, 'collector', 'rotated', source=self.source)
        installed = self.destination / 'nested/vector.toml'
        self.assertEqual(list(self.destination.rglob('*.toml')), [installed])
        self.assertEqual(installed.stat().st_mode & 0o777, 0o600)
        self.assertEqual(tomllib.loads(installed.read_text())['sinks']['clickhouse']['auth']['password'], 'rotated')
        self.assertEqual((source / 'vector.toml').read_text(), FIXTURE)
        self.assertEqual(list(self.destination.rglob('*.bak')), [])

    def test_validation_precedes_any_writes_and_does_not_log_bad_toml(self):
        (self.source / 'first.toml').write_text(FIXTURE)
        (self.source / 'last.toml').write_text('fixture-secret = bad.tld')
        with (
            patch.object(vector, 'validate_ca_file'),
            self.assertRaisesRegex(ValueError, '^Invalid ClickHouse sink configuration in last.toml$') as failure,
        ):
            vector.process_directory(self.destination, self.ca, 'collector', self.password, source=self.source)
        self.assertIsNone(failure.exception.__cause__)
        self.assertFalse(self.destination.exists())

    def test_install_refuses_invalid_paths_and_unconfigured_credentials(self):
        configuration = self.source / 'vector.toml'
        (self.root / 'source-link').symlink_to(self.source)
        self.destination.parent.mkdir()
        self.destination.symlink_to(self.source)
        with patch.object(vector, 'validate_ca_file'):
            for source, username, password, message in (
                (self.source, '', self.password, 'Configure ClickHouse credentials'),
                (self.source, 'collector', '', 'Configure ClickHouse credentials'),
                (self.root / 'absent', 'collector', self.password, 'regular Vector configuration'),
                (self.root / 'source-link', 'collector', self.password, 'regular Vector configuration'),
                (self.source, 'collector', self.password, 'regular Vector configuration'),
            ):
                with self.subTest(source=source, message=message), self.assertRaisesRegex(ValueError, message):
                    vector.process_directory(self.destination, self.ca, username, password, source=source)

            self.destination.unlink()
            with self.assertRaisesRegex(ValueError, 'No ClickHouse Vector configuration'):
                vector.process_directory(self.source, self.ca, 'collector', self.password)

            configuration.symlink_to(self.ca)
            with self.assertRaisesRegex(ValueError, 'regular Vector configuration file'):
                vector.process_directory(self.destination, self.ca, 'collector', self.password, source=self.source)

            configuration.unlink()
            configuration.write_text(FIXTURE)
            self.destination.mkdir()
            (self.destination / 'vector.toml').symlink_to(self.ca)
            with self.assertRaisesRegex(ValueError, 'regular Vector destination'):
                vector.process_directory(self.destination, self.ca, 'collector', self.password, source=self.source)
        self.assertEqual(self.ca.read_text(), 'fixture')

    def test_cli_status_reflects_validation_and_output_omits_password(self):
        self.destination.mkdir(parents=True)
        (self.destination / 'vector.toml').write_text(FIXTURE)
        env = {'VECTOR_DIR': str(self.destination.parent), 'SSL_TLS_CERTS_DIR': str(self.root),
               'CLICKHOUSE_PASSWORD': self.password}
        output = StringIO()
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(vector, 'load_installer_env'),
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            self.assertEqual(vector.main([]), 1)
            with patch.object(vector, 'validate_ca_file'):
                self.assertEqual(vector.main(['--debug']), 0)
        self.assertIn('Configured 1 Vector files', output.getvalue())
        self.assertNotIn('fixture "quoted"', output.getvalue())
        self.assertNotIn('old', output.getvalue())

    def test_module_cli_is_available_to_installer(self):
        result = subprocess.run([sys.executable, '-m', vector.__name__, '--help'],
                                check=True, capture_output=True, text=True)
        self.assertIn('--source', result.stdout)

    def test_installer_passes_source_and_destination_without_shell_expansion(self):
        with (
            patch.object(setup_network_monitoring, 'VECTOR_SETUP_DIR', str(self.root / 'vector templates')),
            patch.object(setup_network_monitoring, 'VECTOR_DIR', str(self.destination.parent)),
            patch.object(setup_network_monitoring, 'run_cmd_with_realtime_output') as run,
        ):
            setup_network_monitoring.setup_vector()
            command = run.call_args_list[3]
            self.assertEqual(command.args[0], [
                sys.executable, '-m', vector.__name__, '--source', str(self.root / 'vector templates/config'),
            ])
            self.assertEqual(command.kwargs['env']['VECTOR_DIR'], str(self.destination.parent))
            self.assertTrue(command.kwargs['check'])
            self.assertEqual(run.call_args.args[0], ['chmod', '755', '/var/lib/vector'])
