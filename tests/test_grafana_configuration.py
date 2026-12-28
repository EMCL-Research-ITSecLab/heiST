"""Exercise Grafana setup without touching an installed service or host."""
from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import requests

from heist.monitoring.grafana import configure_grafana


class GrafanaConfigurationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        (root / 'fullchain.pem').write_bytes(b'fixture certificate')
        (root / 'privkey.pem').write_bytes(b'fixture key')
        self.settings = {'SSL_TLS_CERTS_DIR': str(root), 'MONITORING_HOST': 'grafana.example.invalid'}
        self.client = MagicMock(origin='https://grafana.example.invalid', certificate='/ca.pem')
        self.client.session.auth = ('admin', 'fixture-new-password')
        self.ssh = self.enterContext(patch.object(configure_grafana, 'SSH')).return_value
        self.sleep = self.enterContext(patch.object(configure_grafana.time, 'sleep'))

    def response(self, status_code):
        response = MagicMock()
        response.__enter__.return_value.status_code = status_code
        return response

    def test_bootstrap_installs_private_tls_and_retries_the_verified_connection(self):
        request = self.client.session.request
        request.side_effect = [requests.ConnectionError(), self.response(503), self.response(200)]
        configure_grafana.bootstrap(self.client, self.settings)
        inputs = [call for call in self.ssh.run.call_args_list if 'input' in call.kwargs]
        chain, key, service = inputs
        self.assertEqual(chain.kwargs['input'], b'fixture certificate')
        self.assertEqual(key.kwargs['input'], b'fixture key')
        self.assertEqual(key.args[0][-3:], ['grafana', '0640', '/etc/grafana/heist-tls/privkey.pem'])
        self.assertIn(b'GF_AUTH_ANONYMOUS_ENABLED=false', service.kwargs['input'])
        self.assertEqual(self.ssh.run.call_args.args[0], ['sudo', '-n', 'systemctl', 'restart', 'grafana-server'])
        self.assertEqual(self.sleep.call_count, 2)
        for call in request.call_args_list:
            self.assertEqual(call.args[0], 'GET')
            self.assertEqual(call.kwargs['verify'], '/ca.pem')
            self.assertFalse(call.kwargs['allow_redirects'])

    def test_bootstrap_only_rotates_the_default_login_after_verified_unauthorized_response(self):
        request = self.client.session.request
        for status in (200, 403):
            with self.subTest(status=status):
                request.reset_mock()
                request.side_effect = [self.response(401), self.response(status)]
                if status == 200:
                    configure_grafana.bootstrap(self.client, self.settings)
                else:
                    with self.assertRaisesRegex(RuntimeError, 'initial password change'):
                        configure_grafana.bootstrap(self.client, self.settings)
                self.assertEqual(request.call_args.args, ('PUT', self.client.origin + '/api/user/password'))
                self.assertEqual(request.call_args.kwargs['verify'], '/ca.pem')
                self.assertEqual(request.call_args.kwargs['auth'], ('admin', 'admin'))
                self.assertEqual(request.call_args.kwargs['json']['newPassword'], self.client.session.auth[1])

    def test_bootstrap_refuses_unsafe_credentials_and_empty_tls_before_ssh(self):
        for auth in (('operator', 'fixture-secret'), ('admin', 'admin')):
            with self.subTest(auth=auth):
                self.client.session.auth = auth
                with self.assertRaisesRegex(ValueError, 'new password'):
                    configure_grafana.bootstrap(self.client, self.settings)
        self.client.session.auth = ('admin', 'fixture-secret')
        (Path(self.settings['SSL_TLS_CERTS_DIR']) / 'privkey.pem').write_bytes(b'')
        with self.assertRaisesRegex(ValueError, 'TLS files are empty'):
            configure_grafana.bootstrap(self.client, self.settings)
        self.ssh.run.assert_not_called()

    def test_readiness_timeout_does_not_send_default_credentials(self):
        request = self.client.session.request
        request.return_value = self.response(503)
        with self.assertRaisesRegex(RuntimeError, 'did not become ready'):
            configure_grafana.bootstrap(self.client, self.settings)
        self.assertEqual(request.call_count, 10)
        self.assertTrue(all(call.args[0] == 'GET' for call in request.call_args_list))

    def test_configure_refuses_failed_lookup_or_creation_before_dashboard_writes(self):
        for lookup, create in ((403, None), (404, 409)):
            with self.subTest(lookup=lookup, create=create):
                self.client.session.request.side_effect = [self.response(lookup), self.response(create)]
                with patch.object(configure_grafana, 'stage') as stage:
                    with self.assertRaisesRegex(RuntimeError, 'datasource'):
                        configure_grafana.configure(self.client, 9090)
                stage.assert_not_called()

    def test_cli_validates_port_and_closes_clients_on_success_and_failure(self):
        with (
            patch.object(configure_grafana, 'load_installer_env'),
            patch.object(configure_grafana, 'HTTPS', return_value=self.client) as https,
            patch.object(configure_grafana, 'bootstrap') as bootstrap,
            patch.object(configure_grafana, 'configure', return_value='prom-fixture') as configure,
            redirect_stdout(io.StringIO()) as stdout,
            redirect_stderr(io.StringIO()) as stderr,
        ):
            with patch.dict(configure_grafana.os.environ, {'PROMETHEUS_PORT': '0'}):
                with self.assertRaises(SystemExit) as invalid:
                    configure_grafana.main([])
                self.assertEqual(invalid.exception.code, 1)
                https.assert_not_called()
            with patch.dict(configure_grafana.os.environ, {'PROMETHEUS_PORT': '9091'}):
                self.assertEqual(configure_grafana.main(['--bootstrap']), 0)
                bootstrap.assert_called_once()
                configure.assert_called_once_with(self.client, 9091)
                self.assertIn('prom-fixture', stdout.getvalue())
                configure.side_effect = RuntimeError('private response body')
                with self.assertRaises(SystemExit) as failed:
                    configure_grafana.main(['--debug'])
                self.assertEqual(failed.exception.code, 1)
                self.assertEqual(self.client.close.call_count, 2)
                self.assertIn('RuntimeError', stdout.getvalue())
                self.assertNotIn('private response body', stdout.getvalue() + stderr.getvalue())


    def test_module_entrypoint_refuses_an_invalid_port(self):
        environment = Path(self.settings['SSL_TLS_CERTS_DIR']) / 'installer.env'
        environment.touch(mode=0o600)
        result = subprocess.run(
            [sys.executable, '-m', 'heist.monitoring.grafana.configure_grafana'],
            env={**os.environ, 'PROMETHEUS_PORT': '0', 'HEIST_INSTALLER_ENV': str(environment)},
            capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertIn(b'Grafana configuration could not be completed.', result.stderr)
