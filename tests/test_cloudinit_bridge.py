"""Cloud-init bridge installation with temporary configuration and fake commands."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from heist.monitoring import setup_cloudinit_device as bridge


class CloudInitBridgeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.interfaces, self.sysctl, self.iptables = (self.root / name for name in ('interfaces', 'sysctl', 'iptables'))
        self.enterContext(patch.multiple(bridge, INTERFACES_FILE=str(self.interfaces), SYSCTL_FILE=str(self.sysctl),
                                         IPTABLES_FILE=str(self.iptables), BRIDGE_NAME='vmbr-fixture',
                                         BRIDGE_IP='10.32.0.1', BRIDGE_CIDR='20', TARGET_NETWORK='10.32.0.0/20'))
        self.commands = self.enterContext(patch.object(bridge, 'run_cmd', side_effect=self.command_result))
        self.output = StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.output))
        self.fail = None
        self.enterContext(patch.object(sys, 'argv', [bridge.__name__]))
        self.enterContext(patch.object(bridge.script_helper, 'DEBUG_MODE', False))

    def command_result(self, arguments, **options):
        return subprocess.CompletedProcess(arguments, int(arguments == self.fail), '', '')

    def test_complete_install_writes_bridge_and_forwarding_once_and_preserves_existing_entries(self):
        self.fail = ['ip', 'link', 'show', 'dev', 'vmbr-fixture']
        existing = '# iface vmbr-fixture ignored\nauto vmbr-fixture2\niface vmbr-fixture2 inet manual\n'
        self.interfaces.write_text(existing)
        self.sysctl.write_text('# net.ipv4.ip_forward=1\nnet.ipv4.ip_forward=1\nnet.ipv4.ip_forward = 0\n')
        bridge.main()
        new = self.interfaces.read_text()
        self.assertTrue(new.startswith(existing))
        self.assertIn('iface vmbr-fixture inet static\n    address 10.32.0.1/20', new)
        self.assertEqual(self.sysctl.read_text().splitlines()[-1], 'net.ipv4.ip_forward=1')
        self.assertEqual(len(self.iptables.read_text().splitlines()), 3)
        self.commands.assert_has_calls([
            call(['ip', 'link', 'show', 'dev', 'vmbr-fixture'], check=False),
            call(['ip', 'link', 'add', 'name', 'vmbr-fixture', 'type', 'bridge'], check=False),
            call(['ip', 'link', 'set', 'dev', 'vmbr-fixture', 'up'], check=False),
            call(['ip', 'address', 'add', '10.32.0.1/20', 'dev', 'vmbr-fixture'], check=False),
        ])
        forwarding = self.sysctl.read_bytes()
        bridge.enable_ip_forwarding()
        self.assertEqual(self.sysctl.read_bytes(), forwarding)
        self.assertIn('Successfully created Cloud-Init bridge', self.output.getvalue())

    def test_existing_bridge_or_exact_stanza_prevents_changes(self):
        with self.assertRaises(SystemExit) as result:
            bridge.main()
        self.assertEqual(result.exception.code, 1)
        self.commands.assert_called_once()
        self.commands.reset_mock()
        self.fail = ['ip', 'link', 'show', 'dev', 'vmbr-fixture']
        self.interfaces.write_text('iface vmbr-fixture inet static\n')
        with self.assertRaises(SystemExit) as result:
            bridge.main()
        self.assertEqual(result.exception.code, 1)
        self.commands.assert_called_once()

    def test_invalid_configuration_prevents_all_native_changes(self):
        for setting, value in (
            ('BRIDGE_NAME', 'bad name'), ('BRIDGE_IP', '10.32.0.1/20'), ('BRIDGE_CIDR', 'xyz'),
            ('BRIDGE_CIDR', '33'), ('TARGET_NETWORK', 'not-an-ip'), ('TARGET_NETWORK', '10.66.0.0/20'),
        ):
            with self.subTest(setting=setting, value=value), patch.object(bridge, setting, value):
                with self.assertRaises(SystemExit) as result:
                    bridge.main()
                self.assertEqual(result.exception.code, 1)
        self.commands.assert_not_called()

    def test_cannot_persist_uncreated_bridge(self):
        self.commands.side_effect = [
            subprocess.CompletedProcess([], 1), subprocess.CompletedProcess([], 0),
            subprocess.CompletedProcess([], 1),
        ]
        with self.assertRaises(SystemExit) as result:
            bridge.main()
        self.assertEqual(result.exception.code, 1)
        self.assertFalse(self.interfaces.exists())
        self.assertFalse(self.iptables.exists())
        self.assertIn('Bridge creation failed', self.output.getvalue())

    def test_failed_runtime_rule_is_not_persisted_and_persistence_error_is_visible(self):
        self.fail = ['iptables', '-A', 'FORWARD', '-s', '10.32.0.0/20', '-o', 'vmbr0', '-j', 'ACCEPT']
        bridge.setup_nat_and_firewall()
        self.assertEqual(len(self.iptables.read_text().splitlines()), 2)
        self.assertNotIn(' '.join(self.fail), self.iptables.read_text())
        self.assertIn('Failed to set up rule', self.output.getvalue())
        with patch.object(bridge, 'IPTABLES_FILE', str(self.root / 'absent/firewall.conf')):
            bridge.setup_nat_and_firewall()
        self.assertIn('Failed to write rule', self.output.getvalue())

    def test_host_files_with_missing_permissions_are_reported(self):
        self.fail = 'sysctl -w net.ipv4.ip_forward=1'
        bridge.enable_ip_forwarding()
        self.assertIn('Failed to enable IP forwarding temporarily', self.output.getvalue())
        self.assertIn('Failed to update sysctl configuration', self.output.getvalue())
        with patch.object(bridge, 'open', Mock(side_effect=PermissionError('fixture permission')), create=True):
            self.assertFalse(bridge.check_config_exists())
            with self.assertRaises(PermissionError):
                bridge.add_to_interfaces()
        self.assertIn('Permission denied reading', self.output.getvalue())
        self.assertIn('Permission denied writing', self.output.getvalue())

    def test_cli_root_guard_before_any_network_commands(self):
        from heist.monitoring.utils import script_helper
        for uid, expected in ((1000, 1), (0, 0)):
            with (
                self.subTest(uid=uid),
                patch('os.geteuid', return_value=uid),
                patch.object(sys, 'argv', [bridge.__name__, '--help']),
                patch.object(sys.stdout, 'reconfigure', create=True),
                patch.object(script_helper, 'run_cmd') as run,
                self.assertRaises(SystemExit) as result,
            ):
                runpy.run_module(bridge.__name__, run_name='__main__')
            self.assertEqual(result.exception.code, expected)
            run.assert_not_called()
