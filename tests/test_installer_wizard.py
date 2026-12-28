"""Exercise the onboarding editor without touching host configuration."""
from collections import deque
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from dotenv import dotenv_values
from rich.console import Console

from heist.installer import wizard


class WizardTerminalTests(unittest.TestCase):
    def setUp(self):
        self.output = StringIO()
        self.enterContext(patch.object(wizard, 'console', Console(file=self.output, width=100, color_system=None)))

    @unittest.skipUnless(os.name == 'posix', 'POSIX terminal required')
    def test_posix_raw_keys_restore_terminal_and_escape_works_on_its_own(self):
        import pty
        import signal
        import termios
        import tty

        def terminal_timeout(*_):
            raise TimeoutError('Wizard did not return from terminal input')

        previous = signal.signal(signal.SIGALRM, terminal_timeout)
        self.addCleanup(signal.signal, signal.SIGALRM, previous)
        signal.setitimer(signal.ITIMER_REAL, 5)
        self.addCleanup(signal.setitimer, signal.ITIMER_REAL, 0)
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        terminal = os.fdopen(os.dup(slave), 'r')
        self.addCleanup(terminal.close)
        original = termios.tcgetattr(slave)
        setraw = tty.setraw
        for keys, expected in (
            (b'\x1b', 'escape'), (b'\x1b[A', 'up'), (b'\x1bOB', 'down'), (b'\x1b[Z', 'other'),
            (b'\x1b[', 'other'), (b'\x7f', 'back'), (b'\r', 'enter'), (b'Q', 'char:q'),
            (b'\x03', KeyboardInterrupt), (b'\x04', KeyboardInterrupt),
        ):
            def inject(fd):
                setraw(fd)
                os.write(master, keys)

            with self.subTest(keys=keys), patch.object(sys, 'stdin', terminal), patch.object(tty, 'setraw', inject):
                if expected is KeyboardInterrupt:
                    with self.assertRaises(KeyboardInterrupt):
                        wizard.read_key_event()
                else:
                    self.assertEqual(wizard.read_key_event(), expected)
                self.assertEqual(termios.tcgetattr(slave), original)

    def test_windows_scan_codes_and_keyboard_interrupt(self):
        for keys, expected in (
            ('\xe0H', 'up'), ('\x00P', 'down'), ('\xe0X', 'other'), ('\r', 'enter'),
            ('\x1b', 'escape'), ('\x08', 'back'), ('Z', 'char:z'), ('\x03', KeyboardInterrupt),
        ):
            windows = SimpleNamespace(getwch=Mock(side_effect=list(keys)))
            with self.subTest(keys=keys), patch.dict(sys.modules, {'msvcrt': windows}), patch.object(os, 'name', 'nt'):
                if expected is KeyboardInterrupt:
                    with self.assertRaises(KeyboardInterrupt):
                        wizard.read_key_event()
                else:
                    self.assertEqual(wizard.read_key_event(), expected)

    def test_fallback_menu_offers_same_default_and_back_action_as_arrow_menu(self):
        with patch.object(wizard, 'supports_arrow_navigation', return_value=False), patch.object(wizard.Prompt, 'ask') as ask:
            ask.side_effect = ['2', 'b']
            options = ['Proxmox', 'Save']
            self.assertEqual(wizard.arrow_select_menu('Title', 'Choose', options, initial_index=8,
                                                      divider_before=1, action_start_index=1), 1)
            self.assertEqual(ask.call_args.kwargs['default'], '2')
            self.assertIsNone(wizard.arrow_select_menu('Title', 'Choose', options, allow_back=True))
            self.assertIn('b', ask.call_args.kwargs['choices'])
        self.assertIn('Actions', self.output.getvalue())

    def test_arrow_menu_wraps_and_back_is_contextual(self):
        with patch.object(wizard, 'supports_arrow_navigation', return_value=True), patch.object(wizard, 'read_key_event') as event:
            event.side_effect = ['escape', 'up', 'down', 'down', 'enter', 'back']
            arguments = ('Title', 'Choose', ['First', 'Second'])
            self.assertEqual(wizard.arrow_select_menu(*arguments, option_details=['First help', 'Second help'],
                                                      divider_before=1, action_start_index=1, initial_index=-1), 1)
            self.assertIsNone(wizard.arrow_select_menu(*arguments, allow_back=True))
        self.assertIn('Second help', self.output.getvalue())

    def test_arrow_keys_require_input_and_output_terminals(self):
        for input_tty, output_tty in ((True, True), (True, False), (False, True)):
            with (
                self.subTest(input_tty=input_tty, output_tty=output_tty),
                patch.object(sys.stdin, 'isatty', return_value=input_tty),
                patch.object(sys.stdout, 'isatty', return_value=output_tty),
            ):
                self.assertEqual(wizard.supports_arrow_navigation(), input_tty and output_tty)

    def test_empty_menu_and_mismatched_details_fail_early(self):
        with self.assertRaisesRegex(ValueError, 'empty'):
            wizard.arrow_select_menu('Title', 'Choose', [])
        with self.assertRaisesRegex(ValueError, 'length'):
            wizard.arrow_select_menu('Title', 'Choose', ['option'], option_details=[])

    def test_clear_screen_fallback_writes_ansi_and_redraws_header(self):
        with (
            patch.object(wizard, 'supports_arrow_navigation', return_value=True),
            patch.object(wizard.console, 'clear', side_effect=OSError('fixture clear')),
        ):
            wizard.clear_screen()
        self.assertIn('\x1b[2J\x1b[3J\x1b[H', self.output.getvalue())
        self.assertIn('heiST configuration editor', self.output.getvalue())

    def test_prefill_cleans_up_readline_hook_on_success_failure_and_interrupt(self):
        editor = Mock()
        calls = []

        def input_with_prefill(label):
            calls.append(label)
            editor.set_startup_hook.call_args.args[0]()
            return 'replacement'

        with (
            patch.dict(sys.modules, {'readline': editor}),
            patch.object(sys.stdout, 'isatty', side_effect=[True, False, False, False]),
            patch('builtins.input', side_effect=input_with_prefill),
        ):
            self.assertEqual(wizard.prompt_with_editable_prefill('Host', 'existing'), 'replacement')
            self.assertEqual(wizard.prompt_with_editable_prefill('Host', 'existing'), 'replacement')
            editor.insert_text.assert_has_calls([call('existing'), call('existing')])
            self.assertIn('\x1b', calls[0])
            self.assertNotIn('\x1b', calls[1])
            with patch('builtins.input', side_effect=OSError('readline unavailable')), patch.object(wizard.Prompt, 'ask', return_value='fallback'):
                self.assertEqual(wizard.prompt_with_editable_prefill('Host', ''), 'fallback')
            with patch('builtins.input', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                wizard.prompt_with_editable_prefill('Host', '')
            editor.set_startup_hook.assert_called_with()
        with patch.object(os, 'name', 'nt'), patch.object(wizard.Prompt, 'ask', return_value='windows'):
            self.assertEqual(wizard.prompt_with_editable_prefill('Host', 'existing'), 'windows')


class WizardConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = self.root / 'config/installer.env'
        self.credentials = self.env.with_name('credentials.md')
        self.output = StringIO()
        self.enterContext(patch.multiple(
            wizard, ENV_FILE_PATH=self.env, CREDENTIALS_MD_PATH=self.credentials,
            console=Console(file=self.output, width=110, color_system=None),
        ))
        self.enterContext(patch.object(wizard, 'supports_arrow_navigation', return_value=False))

    def test_defaults_are_complete_and_do_not_generate_a_proxmox_password(self):
        defaults = wizard.build_generated_password_defaults()
        self.assertIn('LECTURE_SIGNUP_TOKEN', defaults)
        self.assertIn('WEBSITE_ADMIN_PASSWORD', defaults)
        self.assertNotIn('PROXMOX_PASSWORD', defaults)
        for password in (wizard.generate_password_value(), wizard.generate_password_without_special()):
            self.assertTrue(any(c.islower() for c in password))
            self.assertTrue(any(c.isupper() for c in password))
            self.assertTrue(any(c.isdigit() for c in password))
            self.assertTrue(any(not c.isalnum() for c in password))
        self.assertTrue(wizard.generate_password_without_special().endswith('!'))

    def test_load_prefers_saved_values_then_environment_and_keeps_custom_keys(self):
        self.env.parent.mkdir()
        self.env.write_text('PROXMOX_HOST="saved.example"\nWEBSITE_ADMIN_PASSWORD=""\nCUSTOM="${ENV_REFERENCE}"\nUNBOUND\n')
        with (
            patch.dict(os.environ, {'PROXMOX_HOST': 'from-env', 'PROXMOX_PORT': '12345', 'ENV_REFERENCE': 'expanded'}, clear=True),
            patch.object(wizard, 'build_generated_password_defaults', return_value={'WEBSITE_ADMIN_PASSWORD': 'generated'}),
        ):
            values = wizard.load_current_values()
        self.assertEqual(values['PROXMOX_HOST'], 'saved.example')
        self.assertEqual(values['PROXMOX_PORT'], '12345')
        self.assertEqual(values['WEBSITE_ADMIN_PASSWORD'], 'generated')
        self.assertEqual(values['CUSTOM'], '${ENV_REFERENCE}')
        self.assertNotIn('UNBOUND', values)

    def test_write_round_trips_advanced_and_custom_settings_and_protects_files(self):
        password = 'test-secret \\ "quoted"'
        values = {**wizard.DEFAULTS, 'GRAFANA_PASSWORD': password, 'APT_LOCK_TIMEOUT': '450', 'CUSTOM': '${LITERAL}'}
        wizard.write_env_file(values)
        parsed = dotenv_values(self.env, interpolate=False)
        self.assertEqual(parsed['GRAFANA_PASSWORD'], password)
        self.assertEqual(parsed['APT_LOCK_TIMEOUT'], '450')
        self.assertEqual(parsed['CUSTOM'], '${LITERAL}')
        self.assertTrue({spec.name for spec in wizard.ALL_FIELD_SPECS} <= parsed.keys())
        for path in (self.env, self.credentials):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn(password, self.credentials.read_text())
        self.assertNotIn(password, self.output.getvalue())

    def test_field_validation_accepts_boundaries_and_rejects_bad_values(self):
        cases = (
            ('port', ' 1 ', '1'), ('port', '65535', '65535'), ('port', '0', None), ('port', 'x', None),
            ('integer', '0', '0'), ('integer', '-1', None), ('integer', '1.0', None),
            ('ip', 'fd12::1', 'fd12::1'), ('ip', '999.0.0.1', None),
            ('interface', '192.0.2.1/24', '192.0.2.1/24'), ('interface', 'e0', None),
            ('hostname', 'pve.local', 'pve.local'), ('hostname', 'two names', None),
            ('ip_or_host', '192.0.2.3', '192.0.2.3'), ('ip_or_host', 'broken name', None),
            ('text', '  yes ', 'yes'), ('text', ' ', None),
        )
        for kind, raw, expected in cases:
            with self.subTest(kind=kind, raw=raw):
                spec = wizard.FieldSpec('TEST', 'Example', kind=kind)
                if expected is None:
                    with self.assertRaises(ValueError):
                        wizard.validate_value(spec, raw)
                else:
                    self.assertEqual(wizard.validate_value(spec, raw), expected)
        self.assertEqual(wizard.validate_value(wizard.FieldSpec('TEST', 'Optional', required=False), ''), '')

    def test_field_prompts_retry_invalid_values_and_never_render_full_secrets(self):
        password = 'do-not-display-password'
        secret = wizard.FieldSpec('SECRET', 'Password', kind='secret', secret=True)
        host = wizard.FieldSpec('HOST', 'Host', kind='ip', example='192.0.2.1')
        with patch.object(wizard.Prompt, 'ask', side_effect=[' ', 'replacement']) as ask:
            self.assertEqual(wizard.prompt_field(secret, {'SECRET': password}), 'replacement')
            self.assertFalse(ask.call_args.kwargs['show_default'])
            self.assertTrue(ask.call_args.kwargs['password'])
        with patch.object(wizard, 'prompt_with_editable_prefill', side_effect=['bad', '192.0.2.1']):
            self.assertEqual(wizard.prompt_field(host, {}), '192.0.2.1')
        self.assertNotIn(password, self.output.getvalue())
        self.assertIn('Please try again.', self.output.getvalue())
        self.assertEqual(wizard.mask_value('pin', True), '***')

    def test_section_editor_counts_changes_and_identifies_missing_required_fields(self):
        first = wizard.FieldSpec('FIRST', 'First', description='Fixture override')
        second = wizard.FieldSpec('SECOND', 'Second', required=False)
        section = wizard.SectionSpec('Fixture', 'Fixture settings', [first, second])
        values, original = {'SECOND': 'stable'}, {'SECOND': 'stable'}
        with patch.object(wizard, 'arrow_select_menu', side_effect=[0, None]) as select, patch.object(wizard, 'prompt_field', return_value='changed'):
            wizard.edit_section_menu(section, values, original)
        self.assertIn('[missing]', select.call_args_list[0].args[2][0])
        self.assertIn('[unchanged]', select.call_args_list[0].args[2][1])
        self.assertEqual(select.call_args.kwargs['option_details'][0], 'Fixture override')
        self.assertEqual(wizard.section_changed_count(section, values, original), 1)
        wizard.console.print(wizard.build_section_menu_table([section], values, original))
        wizard.console.print(wizard.build_fields_table(section, {}, original))
        self.assertIn('1/2', self.output.getvalue())
        self.assertIn('missing', self.output.getvalue())

    def test_full_menu_switch_review_reject_save_and_final_save(self):
        values = {'PROXMOX_HOSTNAME': 'old', 'PROXMOX_PASSWORD': 'private-fixture-password'}
        original = dict(values)
        choices = deque(['Edit section:', 'Switch to advanced', 'Review changed', 'Switch to simple',
                         'Save configuration', 'Exit without saving', 'Save configuration'])
        states = []

        def select(title, prompt, options, **kwargs):
            if title != 'Configuration menu':
                return 0 if values['PROXMOX_HOSTNAME'] == 'old' else None
            states.append(prompt.splitlines()[0])
            prefix = choices.popleft()
            return next(i for i, option in enumerate(options) if option.startswith(prefix))

        with (
            patch.object(wizard, 'arrow_select_menu', side_effect=select),
            patch.object(wizard, 'prompt_field', return_value='updated'),
            patch.object(wizard.Prompt, 'ask', return_value=''),
            patch.object(wizard.Confirm, 'ask', side_effect=[False, False, True]),
        ):
            self.assertEqual(wizard.run_configuration_menu('simple', values, original), (values, 'save'))
        self.assertIn('Mode: advanced', states)
        self.assertEqual(dotenv_values(self.env)['PROXMOX_HOSTNAME'], 'updated')
        self.assertNotIn(values['PROXMOX_PASSWORD'], self.output.getvalue())
        self.assertFalse(choices)

    def test_main_saves_or_quits_with_real_fallback_prompts(self):
        for transcript, saved in (('5\n', False), ('4\ny\n', True)):
            with (
                self.subTest(saved=saved),
                patch.object(sys, 'stdin', StringIO(transcript)),
                patch.object(wizard, 'load_dotenv'),
            ):
                if saved:
                    wizard.main(['--mode', 'simple'])
                else:
                    with self.assertRaises(SystemExit) as result:
                        wizard.main(['--mode', 'simple'])
                    self.assertEqual(result.exception.code, 0)
                self.assertEqual(self.env.is_file(), saved)

        with patch.object(wizard, 'load_dotenv') as load, patch.object(sys, 'stdin', StringIO('5\n')):
            with self.assertRaises(SystemExit) as result:
                wizard.main(['--mode', 'simple'])
            self.assertEqual(result.exception.code, 0)
            load.assert_called_once_with(self.env, override=False)

    def test_ctrl_c_offers_to_save_and_second_interrupt_exits_cleanly(self):
        values = {'PROXMOX_HOST': 'new'}
        for answer in (False, True, KeyboardInterrupt()):
            with (
                self.subTest(answer=answer),
                patch.object(wizard, 'load_dotenv'),
                patch.object(wizard, 'load_current_values', return_value=values),
                patch.object(wizard, 'run_configuration_menu', side_effect=KeyboardInterrupt),
                patch.object(wizard.Confirm, 'ask', side_effect=[answer]),
                self.assertRaises(SystemExit) as result,
            ):
                wizard.main(['--mode', 'simple'])
            self.assertEqual(result.exception.code, 1)
            self.assertEqual(self.env.exists(), answer is True)
            self.env.unlink(missing_ok=True)

    def test_cli_errors_and_admission_guards(self):
        with patch.object(wizard, 'load_dotenv'), patch.object(wizard, 'load_current_values', side_effect=OSError('fixture')), self.assertRaises(SystemExit) as exit:
            wizard.main(['--mode', 'advanced'])
        self.assertEqual(exit.exception.code, 1)
        with self.assertRaisesRegex(RuntimeError, 'Provisioning is gated'):
            wizard.run_selected_action('provision')
        with patch.object(wizard, 'arrow_select_menu', side_effect=[1, 0]):
            self.assertEqual(wizard.choose_mode(), 'advanced')
            self.assertEqual(wizard.choose_mode(), 'simple')
        result = subprocess.run([sys.executable, '-m', wizard.__name__, '--help'], capture_output=True, text=True, check=True)
        self.assertIn('--mode', result.stdout)
