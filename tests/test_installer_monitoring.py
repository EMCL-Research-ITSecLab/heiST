"""Monitoring setup projects secrets and runs only validated Python modules."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from dotenv import dotenv_values

from heist.installer import monitoring
from heist.monitoring.utils import script_helper


class MonitoringInstallerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.monitoring = self.root / 'monitoring'
        self.backend = self.root / 'backend/.env'
        self.grafana = self.monitoring / 'grafana'
        self.vector = self.monitoring / 'vector'
        self.enterContext(patch.object(monitoring, 'MONITORING_FILES_DIR', str(self.monitoring)))
        self.enterContext(patch.object(monitoring, 'load_dotenv'))
        self.enterContext(patch.object(monitoring, 'DEBUG_MODE', False))
        self.output = StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.output))
        self.environment = {
            **{name: value for name, value in os.environ.items()
               if name.startswith('COVERAGE_') or name in ('PYTHONPATH', 'PYTHONDONTWRITEBYTECODE')},
            'HEIST_INSTALLER_ENV': str(self.root / 'absent.env'),
            'HEIST_BACKEND_ENV': str(self.backend),
            'GRAFANA_FILES_SETUP_DIR': str(self.grafana),
            'VECTOR_FILES_DIR': str(self.vector),
            'IPTABLES_FILE': '/private/firewall.sh',
            'GRAFANA_CA_FILE': '/private/grafana-ca.pem',
            'GRAFANA_PINNED_CERTIFICATE_FILE': '/private/pinned.pem',
            'GRAFANA_PASSWORD': 'grafana-password',
            'CLICKHOUSE_USER': 'collector',
            'CLICKHOUSE_PASSWORD': 'password \\path "with quotes"\nWAZUH_API_PORT=1',
            'WAZUH_API_USER': 'monitor-reader',
            'WAZUH_API_PORT': '55000',
            'WAZUH_API_PASSWORD': 'wazuh-password',
            'UNRELATED_SECRET': 'unrelated-secret',
        }
        self.enterContext(patch.dict(os.environ, self.environment, clear=True))

    def test_environment_only_writes_all_projections_privately_and_never_logs_secrets(self):
        self.backend.parent.mkdir()
        original = b'# Operator settings\r\nexport WAZUH_API_USER = "existing-user"\r\n'
        self.backend.write_bytes(original)
        self.backend.chmod(0o644)
        with (
            patch.object(sys, 'argv', [monitoring.__name__, '--env-only']),
            patch.object(script_helper, 'DEBUG_MODE', True),
            patch.object(monitoring, 'execute_all_scripts') as execute,
            self.assertRaises(SystemExit) as result,
        ):
            monitoring.main()
        self.assertEqual(result.exception.code, 0)
        execute.assert_not_called()
        paths = {name: directory / '.env' for name, directory in (
            ('monitoring', self.monitoring), ('grafana', self.grafana), ('vector', self.vector),
            ('backend', self.backend.parent),
        )}
        values = {name: dotenv_values(path, interpolate=False) for name, path in paths.items()}
        for name, path in paths.items():
            with self.subTest(name=name):
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertNotIn('UNRELATED_SECRET', values[name])
        for key in ('IPTABLES_FILE', 'WAZUH_API_USER', 'GRAFANA_CA_FILE', 'CLICKHOUSE_PASSWORD'):
            self.assertEqual(values['monitoring'][key], self.environment[key])
        self.assertEqual(values['grafana']['GRAFANA_PINNED_CERTIFICATE_FILE'],
                         self.environment['GRAFANA_PINNED_CERTIFICATE_FILE'])
        self.assertEqual(values['vector']['CLICKHOUSE_PASSWORD'], self.environment['CLICKHOUSE_PASSWORD'])
        self.assertNotIn('GRAFANA_PASSWORD', values['vector'])
        self.assertNotIn('CLICKHOUSE_PASSWORD', values['grafana'])
        self.assertNotIn('GRAFANA_PASSWORD', values['backend'])
        self.assertEqual(values['backend']['WAZUH_API_USER'], 'existing-user')
        self.assertEqual(values['backend']['WAZUH_API_PORT'], '55000')
        self.assertTrue(self.backend.read_bytes().startswith(original))
        self.assertTrue(monitoring.setup_backend_environment())
        self.assertEqual(self.backend.read_bytes().count(b'# Monitoring settings'), 1)
        for key in ('GRAFANA_PASSWORD', 'WAZUH_API_PASSWORD', 'UNRELATED_SECRET'):
            self.assertNotIn(self.environment[key], self.output.getvalue())
        self.assertNotIn('WAZUH_API_PORT=1', self.output.getvalue())

    def test_missing_settings_and_write_failures_are_reported(self):
        with patch.dict(os.environ, {}, clear=True):
            for setup in (monitoring.setup_environment, monitoring.setup_grafana_environment,
                          monitoring.setup_vector_environment, monitoring.setup_backend_environment):
                with self.subTest(setup=setup.__name__):
                    self.assertFalse(setup())
        with patch.object(monitoring, 'write_file', side_effect=OSError('fixture write failed')):
            self.assertFalse(monitoring.setup_environment())
            self.assertFalse(monitoring.setup_backend_environment())
        self.assertFalse(self.backend.exists())

    def test_module_commands_preserve_bootstrap_arguments(self):
        script = self.grafana / 'configure_grafana.py'
        script.parent.mkdir(parents=True)
        script.touch()
        step = {'name': 'Grafana', 'path': str(script), 'description': 'fixture', 'arguments': ('--bootstrap',)}
        with patch.object(monitoring, 'run_cmd_with_realtime_output', return_value=0) as run:
            self.assertTrue(monitoring.execute_script(step))
            run.assert_called_once_with([sys.executable, '-m', 'heist.monitoring.grafana.configure_grafana',
                                         '--bootstrap'], check=False)
            with patch.object(monitoring, 'DEBUG_MODE', True):
                self.assertEqual(monitoring.get_script_command(script)[-1], '--debug')
            run.return_value = 22
            self.assertFalse(monitoring.execute_script(step))
            run.side_effect = subprocess.TimeoutExpired('fixture', 5)
            self.assertFalse(monitoring.execute_script(step))
            script.unlink()
            self.assertFalse(monitoring.execute_script(step))
        for file in ('not-module-name.py', 'config.toml', '../other.py'):
            with self.subTest(file=file), self.assertRaises(ValueError):
                monitoring.get_script_command(self.monitoring / file)

    def test_orchestrator_validates_all_steps_before_launch_and_reports_failed_steps(self):
        self.monitoring.mkdir()
        src, next_src = (self.monitoring / name for name in ('first.py', 'second.py'))
        src.touch()
        first = {'name': 'First', 'path': str(src), 'description': 'fixture'}
        second = {'name': 'Second', 'path': str(next_src), 'description': 'fixture'}
        with ExitStack() as stack:
            stack.enter_context(patch.object(monitoring, 'SCRIPTS', [first, second]))
            for name in ('setup_environment', 'setup_grafana_environment', 'setup_vector_environment',
                         'setup_backend_environment'):
                stack.enter_context(patch.object(monitoring, name, return_value=True))
            execute = stack.enter_context(patch.object(monitoring, 'execute_script'))
            stack.enter_context(patch.object(monitoring.time, 'sleep'))
            self.assertEqual(monitoring.validate_scripts(), (False, [str(next_src)]))
            self.assertFalse(monitoring.execute_all_scripts())
            execute.assert_not_called()
            next_src.touch()
            execute.side_effect = [False, True, True, True]
            self.assertFalse(monitoring.execute_all_scripts())
            self.assertTrue(monitoring.execute_all_scripts())
            self.assertEqual(execute.call_args_list, [call(first), call(second)] * 2)
            execute.reset_mock()
            monitoring.setup_grafana_environment.return_value = False
            self.assertFalse(monitoring.execute_all_scripts())
            execute.assert_not_called()
        self.assertIn('Failed scripts: First', self.output.getvalue())

    def test_cli_status_handles_interruptions_and_unexpected_failures(self):
        for result, code in ((True, 0), (False, 1), (KeyboardInterrupt(), 1), (RuntimeError('fixture failure'), 1)):
            with (
                self.subTest(result=result),
                patch.object(sys, 'argv', [monitoring.__name__]),
                patch.object(monitoring, 'execute_all_scripts',
                             Mock(side_effect=[result])),
                self.assertRaises(SystemExit) as failure,
            ):
                monitoring.main()
            self.assertEqual(failure.exception.code, code)
        self.assertIn('Execution interrupted', self.output.getvalue())

    def test_list_mode_does_not_run_setup_and_real_cli_resolves(self):
        module = self.monitoring / 'present.py'
        self.monitoring.mkdir()
        module.touch()
        steps = [{'name': 'Present', 'description': 'fixture', 'path': str(module)},
                 {'name': 'Absent', 'description': 'fixture', 'path': str(self.monitoring / 'absent.py')}]
        with (
            patch.object(sys, 'argv', [monitoring.__name__, '--list-scripts']),
            patch.object(monitoring, 'SCRIPTS', steps),
            patch.object(monitoring, 'execute_all_scripts') as execute,
        ):
            monitoring.main()
        execute.assert_not_called()
        self.assertIn('Status: Available', self.output.getvalue())
        self.assertIn('Status: Missing', self.output.getvalue())
        result = subprocess.run([sys.executable, '-m', monitoring.__name__, '--list-scripts'],
                                check=True, capture_output=True, text=True)
        self.assertIn('Configure Grafana', result.stdout)
