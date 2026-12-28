"""Check installer admission and restart behaviour without installing host packages."""
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from heist.installer import bootstrap


class InstallerBootstrapTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_command_errors_preserve_exit_status_and_diagnostics(self):
        command = ['fixture', '--check']
        success = subprocess.CompletedProcess(command, 0)
        failed = subprocess.CompletedProcess(command, 9, stdout=b'out', stderr=b'error')
        with patch.object(bootstrap.subprocess, 'run', side_effect=[success, failed]):
            bootstrap._run_bootstrap_command(command, 'fixture')
            with self.assertRaises(subprocess.CalledProcessError) as error:
                bootstrap._run_bootstrap_command(command, 'fixture')
        self.assertEqual((error.exception.returncode, error.exception.cmd), (9, command))
        self.assertEqual((error.exception.stdout, error.exception.stderr), (b'out', b'error'))

    def test_sudo_and_virtualenv_interpreter_follow_the_platform(self):
        command = ['fixture']
        for name, uid, sudo, expected, binary in (
            ('nt', None, False, command, '.venv/Scripts/python.exe'),
            ('posix', 0, True, command, '.venv/bin/python'),
            ('posix', 1000, True, ['sudo', 'fixture'], '.venv/bin/python'),
            ('posix', 1000, False, command, '.venv/bin/python'),
            ('posix', None, False, command, '.venv/bin/python'),
        ):
            operating_system = SimpleNamespace(name=name)
            if uid is not None:
                operating_system.geteuid = lambda: uid
            with (
                self.subTest(name=name, uid=uid, sudo=sudo),
                patch.object(bootstrap, 'os', operating_system),
                patch.object(bootstrap, 'PROJECT_ROOT', self.root),
                patch.object(bootstrap.shutil, 'which', return_value='/usr/bin/sudo' if sudo else None),
            ):
                self.assertEqual(bootstrap._with_optional_sudo(command), expected)
                self.assertEqual(bootstrap._venv_python_path(), self.root / binary)

    def test_debian_release_parsing_is_independent_of_host(self):
        os_release = self.root / 'os-release'
        with patch.object(bootstrap, 'Path', return_value=os_release):
            self.assertIsNone(bootstrap._parse_debian_version_full())
            os_release.write_text('ID=ubuntu\n')
            self.assertIsNone(bootstrap._parse_debian_version_full())
            os_release.write_text('ID=debian\nDEBIAN_VERSION_FULL="13.1"\n')
            self.assertEqual(bootstrap._parse_debian_version_full(), '13.1')
        self.assertTrue(bootstrap._version_ge('13.1', '13.0'))
        self.assertFalse(bootstrap._version_ge('12.10', '13.0'))

    def test_platform_package_selection_is_checked_without_running_apt(self):
        for name, version, paths, package, synchronize in (
            ('nt', None, set(), None, False),
            ('posix', None, set(), None, False),
            ('posix', '13.1', {'apt', 'ntpdate'}, 'ntpsec-ntpdate', True),
            ('posix', '12.8', {'apt'}, 'ntpdate', False),
            ('posix', None, {'apt'}, 'ntpdate', False),
        ):
            with (
                self.subTest(name=name, version=version, paths=paths),
                patch.object(bootstrap, 'os', SimpleNamespace(name=name)),
                patch.object(bootstrap.shutil, 'which', side_effect=lambda command: command if command in paths else None),
                patch.object(bootstrap, '_parse_debian_version_full', return_value=version),
                patch.object(bootstrap, '_run_bootstrap_command') as run,
            ):
                bootstrap.install_system_dependencies()
            commands = [call.args[0] for call in run.call_args_list]
            if package is None:
                self.assertEqual(commands, [])
            else:
                self.assertIn(['apt', 'install', '-y', package], commands)
                self.assertIn(['apt', 'update'], commands)
                self.assertIn(['apt', 'install', '-y', 'python3', 'python3-pip'], commands)
                self.assertEqual(['ntpdate', 'time.google.com'] in commands, synchronize)

    def test_python_installer_writes_only_the_fixture_script_and_calls_the_wrapper(self):
        with (
            patch.object(bootstrap, 'SCRIPT_DIR', self.root),
            patch.object(bootstrap, 'PROJECT_ROOT', self.root),
            patch.object(bootstrap, '_run_bootstrap_command') as run,
        ):
            bootstrap._install_python_version_312_and_create_venv()
        script = self.root / 'install_python_3_12.sh'
        self.assertIn('PYTHON_VERSION="3.12.2"', script.read_text())
        self.assertIn(f'VENV_DIR="{self.root}/.venv"', script.read_text())
        self.assertEqual(script.stat().st_mode & 0o777, 0o755)
        self.assertEqual(run.call_args.args[0], [str(script)])

    def test_creates_or_reuses_expected_environment_and_passes_through_cli_arguments(self):
        venv = self.root / '.venv'
        python = venv / 'bin' / 'python'
        python.parent.mkdir(parents=True)
        for version, exists in (((3, 11), False), ((3, 12), False), ((3, 12), True)):
            if exists:
                python.touch()
            with (
                self.subTest(version=version, exists=exists),
                patch.object(bootstrap.sys, 'version_info', version),
                patch.object(bootstrap, '_venv_python_path', return_value=python),
                patch.object(bootstrap, '_install_python_version_312_and_create_venv') as install,
                patch.object(bootstrap, '_run_bootstrap_command') as run,
                patch.object(bootstrap.os, 'execvpe') as restart,
            ):
                bootstrap._bootstrap_into_project_venv(['--debug', 'fixture'])
            self.assertEqual(install.call_count, int(version != (3, 12)))
            self.assertEqual(run.call_count, 2 if version == (3, 12) and not exists else 1)
            if run.call_count == 2:
                self.assertEqual(run.call_args_list[0].args[0], [bootstrap.sys.executable, '-m', 'venv', str(venv)])
            self.assertEqual(run.call_args.args[0],
                             [str(python), '-m', 'pip', 'install', '-r', str(bootstrap.REQUIREMENTS_PATH)])
            self.assertEqual(restart.call_args.args[:2],
                             (str(python), [str(python), '-m', 'heist.installer.cli', '--debug', 'fixture']))
            self.assertEqual(restart.call_args.args[2][bootstrap.BOOTSTRAP_SENTINEL_ENV], '1')

    def test_bootstrap_uses_existing_venv_and_does_not_repeat_host_install_after_restart(self):
        for prefix, sentinel in (('/fixture/venv', ''), ('/fixture/system', ''), ('/fixture/system', '1')):
            with (
                self.subTest(prefix=prefix, sentinel=sentinel),
                patch.object(bootstrap.sys, 'prefix', prefix),
                patch.object(bootstrap.sys, 'base_prefix', '/fixture/system'),
                patch.dict(bootstrap.os.environ, {bootstrap.BOOTSTRAP_SENTINEL_ENV: sentinel}),
                patch.object(bootstrap, '_run_bootstrap_command') as run,
                patch.object(bootstrap, 'install_system_dependencies') as system,
                patch.object(bootstrap, '_bootstrap_into_project_venv') as restart,
            ):
                bootstrap.bootstrap_requirements(('--debug',))
            if prefix.endswith('/venv'):
                self.assertEqual(run.call_args.args[0],
                                 [bootstrap.sys.executable, '-m', 'pip', 'install', '-r', str(bootstrap.REQUIREMENTS_PATH)])
                system.assert_not_called()
                restart.assert_not_called()
            else:
                self.assertEqual(system.call_count, int(sentinel == ''))
                restart.assert_called_once_with(('--debug',))

    def test_bootstrap_reports_dependency_failure_without_restarting(self):
        with (
            patch.object(bootstrap, '_is_running_in_venv', return_value=False),
            patch.dict(bootstrap.os.environ, {bootstrap.BOOTSTRAP_SENTINEL_ENV: ''}),
            patch.object(bootstrap, 'install_system_dependencies', side_effect=subprocess.CalledProcessError(13, ['apt'])),
            patch.object(bootstrap, '_bootstrap_into_project_venv') as restart,
            self.assertRaisesRegex(SystemExit, 'exit code 13'),
        ):
            bootstrap.bootstrap_requirements()
        restart.assert_not_called()
