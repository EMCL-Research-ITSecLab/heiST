"""Validate the installer at file and command boundaries without network access."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import yaml

from heist.monitoring import setup_network_monitoring as setup


class MonitoringSensorConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.rules = self.root / 'rules'
        self.logs = self.root / 'logs'
        self.config = self.root / 'config'
        for directory in (self.rules / 'backend', self.rules / 'dmz', self.logs, self.config):
            directory.mkdir(parents=True)
        self.enterContext(patch.multiple(
            setup, SURICATA_DIR=self.config, SURICATA_RULES_DIR=self.rules, SURICATA_LOG_DIR=self.logs,
            MONITORING_VPN_INTERFACE='fixture_vpn', MONITORING_DMZ_INTERFACE='fixture_dmz',
        ))
        self.output = StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.output))
        self.run = self.enterContext(patch.object(setup, 'run_cmd', return_value=Mock(stdout='validation output')))
        self.realtime = self.enterContext(patch.object(setup, 'run_cmd_with_realtime_output'))

    def test_af_packet_and_pf_ring_keep_sensors_isolated_and_disable_shared_pcap(self):
        for pf_ring, expected, other in ((False, 'af-packet', 'pfring'), (True, 'pfring', 'af-packet')):
            with self.subTest(pf_ring=pf_ring), patch.object(setup, 'DEBUG_MODE', pf_ring):
                args = SimpleNamespace(pf_ring=pf_ring)
                setup.setup_suricata_config(args)
                setup.setup_suricata_dmz_config(args)
                settings = {}
                for role, filename in (('vpn', 'suricata-ctf.yaml'), ('dmz', 'suricata-dmz.yaml')):
                    file = self.config / filename
                    body = yaml.safe_load(file.read_text())
                    self.assertNotIn(other, body)
                    self.assertEqual(body[expected][0]['interface'], f'fixture_{role}')
                    settings[role] = body[expected][0]['cluster-id']
                    outputs = {key: value for output in body['outputs'] for key, value in output.items()}
                    self.assertFalse(outputs['pcap-log']['enabled'])
                    self.assertTrue(outputs['eve-log']['enabled'])
                    self.assertTrue(str(outputs['eve-log']['filename']).endswith(f'eve_{role}.json'))
                    self.run.assert_any_call(['suricata', '-T', '-c', str(file)], check=True)
                self.assertNotEqual(settings['vpn'], settings['dmz'])

    def test_backend_uses_nfqueue_and_writes_only_its_eve_log(self):
        with patch.object(setup, 'DEBUG_MODE', True):
            setup.setup_suricata_backend_config()
        file = self.config / 'suricata-backend.yaml'
        body = yaml.safe_load(file.read_text())
        self.assertEqual(body['nfqueue'][0]['id'], 0)
        self.assertFalse(body['nfqueue'][0]['fail-open'])
        for mode in ('af-packet', 'pfring'):
            self.assertNotIn(mode, body)
        outputs = {key: value for output in body['outputs'] for key, value in output.items()}
        self.assertFalse(outputs['pcap-log']['enabled'])
        self.assertTrue(str(outputs['eve-log']['filename']).endswith('eve_backend.json'))
        self.run.assert_called_once_with(['suricata', '-T', '-c', str(file)], check=True)

    def test_sensor_validation_errors_propagate(self):
        def run(arguments, **options):
            if isinstance(arguments, list) and arguments[:2] == ['suricata', '-T']:
                raise subprocess.CalledProcessError(1, arguments)

        self.run.side_effect = run
        args = SimpleNamespace(pf_ring=False)
        for configure in (lambda: setup.setup_suricata_config(args),
                          lambda: setup.setup_suricata_dmz_config(args),
                          setup.setup_suricata_backend_config):
            with self.subTest(configure=configure), self.assertRaisesRegex(Exception, 'configuration test failed'):
                configure()

    def test_rule_sources_are_populated_before_sensor_validation(self):
        for configure in (
            setup.setup_suricata_disables, setup.setup_suricata_dmz_disables, setup.setup_suricata_backend_disables,
            setup.setup_suricata_rules, setup.setup_suricata_dmz_rules, setup.setup_suricata_backend_rules,
        ):
            configure()
        self.realtime.assert_has_calls([
            call(['suricata-update', '--disable-conf', str(self.config / 'disable.conf')], check=True),
            call(['suricata-update', '--disable-conf', str(self.config / 'dmz-disable.conf'),
                  '--output', str(self.rules / 'dmz')], check=True),
            call(['suricata-update', '--disable-conf', str(self.config / 'backend-disable.conf'),
                  '--output', str(self.rules / 'backend')], check=True),
        ])
        self.assertIn('2200121', (self.config / 'disable.conf').read_text())
        self.assertIn('2200121', (self.config / 'dmz-disable.conf').read_text())
        self.assertIn('2200003', (self.config / 'backend-disable.conf').read_text())
        self.assertIn('check_diff_subnet.lua', (self.rules / 'ctf-custom.rules').read_text())
        self.assertIn('SQL_SERVERS', (self.rules / 'backend/backend-custom.rules').read_text())


class MonitoringInstallerTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(redirect_stderr(StringIO()))
        self.enterContext(patch.object(setup, 'DEBUG_MODE', False))

    def test_both_modes_apply_the_same_post_network_setup_in_order(self):
        for arguments, network_steps in (
            ([], ['create_network_monitoring_device', 'create_network_monitoring_device', 'set_backend_nfqueue_rules']),
            (['--pf_ring', '-d'], ['install_pf_ring']),
        ):
            with self.subTest(arguments=arguments), ExitStack() as stack:
                stack.enter_context(patch.object(sys, 'argv', [setup.__name__, *arguments]))
                common = [
                    'setup_suricata_disables', 'setup_suricata_backend_disables', 'setup_suricata_dmz_disables',
                    'setup_suricata_rules', 'setup_suricata_dmz_rules', 'setup_suricata_backend_rules',
                    'setup_suricata_config', 'setup_suricata_dmz_config', 'setup_suricata_backend_config',
                    'create_ssl', 'setup_zeek', 'setup_vector',
                ]
                tracker = Mock()
                names = {'install_local_packages', 'create_network_monitoring_device', 'set_backend_nfqueue_rules',
                         'install_pf_ring', *common}
                for name in sorted(names):
                    stack.enter_context(patch.object(setup, name, getattr(tracker, name)))
                setup.main()
                self.assertEqual([result[0] for result in tracker.mock_calls],
                                 ['install_local_packages', *network_steps, *common])
                self.assertEqual(tracker.setup_zeek.call_args.args[0].pf_ring, bool(arguments))
                self.assertEqual(setup.DEBUG_MODE, bool(arguments))

    def test_package_failure_exits_before_making_network_changes(self):
        with (
            patch.object(sys, 'argv', [setup.__name__]),
            patch.object(setup, 'install_local_packages', side_effect=OSError('fixture package failure')),
            patch.object(setup, 'create_network_monitoring_device') as create,
            self.assertRaises(SystemExit) as failure,
        ):
            setup.main()
        self.assertEqual(failure.exception.code, 1)
        create.assert_not_called()
