"""Verify warmup topology, readiness and failure recovery without running a VM."""
from contextlib import nullcontext
import ipaddress
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from heist.platform.challenges import warmup
from heist.platform.jobs.journal import RecoveryRequired
from heist.platform.models import Challenge, ChallengeTemplate


class WarmupWorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.template = ChallengeTemplate(7)
        self.challenge = Challenge(101, self.template, '10.128.1.0/24')
        self.database = MagicMock()
        self.cursor = self.database.cursor.return_value.__enter__.return_value

    def topology(self):
        self.cursor.fetchall.side_effect = [
            [(21, 'windows', 'dc', 2, 4), (22, 'linux', 'none', 1, 2)],
            [(31, True, True)], [(31, True, True), (32, False, False)],
            [('example.invalid',)], [('service.invalid',)],
        ]
        warmup.fetch_machines(self.template, self.database)
        warmup.fetch_network_and_connection_templates(self.template, self.database)
        warmup.fetch_domain_templates(self.template, self.database)
        self.cursor.fetchone.side_effect = [(100000021,), (100000022,)]
        with patch.object(warmup, 'clone_vm_api_call') as clone:
            warmup.clone_machines(self.template, self.challenge, self.database)
        self.assertEqual(clone.call_count, 2)
        self.cursor.fetchone.side_effect = [(301,), (302,)]
        with patch.object(warmup.random, 'sample', side_effect=lambda values, n: values[:n]):
            warmup.create_networks_and_connections(self.template, self.challenge, self.database)
        warmup.create_domains(self.template, self.challenge, self.database)

    def test_builds_shared_networks_and_records_domain_and_vm_relationships(self):
        self.topology()
        self.assertEqual(set(self.template.machine_templates), {21, 22})
        self.assertEqual(self.template.machine_templates[21].ram, 4096)
        self.assertEqual(set(self.template.connection_templates), {(21, 31), (22, 31), (22, 32)})
        self.assertEqual(set(self.challenge.networks), {301, 302})
        shared = self.challenge.networks[301]
        self.assertTrue(shared.is_dmz)
        self.assertTrue(shared.accessible)
        self.assertEqual(len(shared.connections), 2)
        self.assertEqual(len({entry.client_ip for entry in shared.connections.values()}), 2)
        self.assertTrue(all(ipaddress.ip_address(entry.client_ip) in ipaddress.ip_network(shared.subnet)
                            for entry in shared.connections.values()))
        self.assertEqual(set(self.challenge.domains), {(100000021, 'example.invalid'),
                                                       (100000022, 'service.invalid')})
        self.assertEqual(self.challenge.machines[100000021].template.child.id, 100000021)

    def test_missing_machine_is_reported_before_creating_a_connection(self):
        self.cursor.fetchall.side_effect = [[(21, 'linux', 'none', 1, 1)], [(31, True, False)]]
        warmup.fetch_machines(self.template, self.database)
        warmup.fetch_network_and_connection_templates(self.template, self.database)
        self.cursor.fetchone.return_value = (301,)
        with self.assertRaisesRegex(ValueError, 'Machine not found for template 21'):
            warmup.create_networks_and_connections(self.template, self.challenge, self.database)
        self.assertEqual(self.challenge.connections, {})
        self.assertTrue(all('INSERT INTO network_connections' not in call.args[0]
                            for call in self.cursor.execute.call_args_list))

    def test_provisioned_instance_identity_and_oversized_vm_ids(self):
        self.cursor.fetchone.return_value = (101, '10.128.1.0/24')
        result = warmup.create_challenge(self.template, self.database, 9)
        self.assertEqual((result.id, result.subnet), (101, '10.128.1.0/24'))
        self.assertEqual(self.cursor.execute.call_args.args[1], (7, 9))
        self.cursor.fetchall.return_value = [(21, 'linux', 'none', 1, 1)]
        warmup.fetch_machines(self.template, self.database)
        self.cursor.fetchone.return_value = (900000000,)
        with patch.object(warmup, 'clone_vm_api_call') as clone:
            with self.assertRaisesRegex(ValueError, 'exceeds maximum limit'):
                warmup.clone_machines(self.template, self.challenge, self.database)
        clone.assert_not_called()

    def test_warmup_database_and_network_steps_precede_ready_publication(self):
        self.challenge.networks = {31: SimpleNamespace(host_device='vrt0000651', router_ip='10.128.1.1')}
        effects = Mock()
        defaults = {name: getattr(effects, name) for name in (
            'require_available_template', 'fetch_machines', 'fetch_network_and_connection_templates',
            'fetch_domain_templates', 'create_challenge', 'clone_machines', 'attach_vrtmon_network',
            'create_networks_and_connections', 'create_domains', 'create_network_devices',
            'wait_for_networks_to_be_up', 'install_network_input_filter', 'attach_networks_to_vms',
            'configure_dnsmasq_instances', 'start_dnsmasq_processes', 'launch_machines',
            'configure_wazuh_for_challenge', 'set_challenge_ready', 'undo_launch_challenge',
        )}
        effects.create_challenge.return_value = self.challenge
        with (
            patch.multiple(warmup, **defaults, launch_timing_logger=Mock(),
                           db_connection_context=lambda: nullcontext(self.database),
                           template_guard=lambda *args, **kwargs: nullcontext(),
                           DNSMASQ_INSTANCES_DIR=str(self.directory / 'dns')),
            patch.dict(warmup.os.environ, {'HEIST_RESEARCH_BIND_WAZUH': '1'}),
            patch('heist.monitoring.research_enrollment.remember', effects.remember),
        ):
            self.assertIs(warmup.warmup_challenge(9, 7, 'fixture-vpn', 'fixture-dmz'), self.challenge)
            self.assertEqual([call[0] for call in effects.mock_calls][-4:],
                             ['launch_machines', 'configure_wazuh_for_challenge', 'remember', 'set_challenge_ready'])
            effects.install_network_input_filter.assert_called_once_with('vrt0000651', '10.128.1.1')
            effects.remember.assert_called_once_with(self.database, self.challenge.machines, warmup.os.environ)
            effects.undo_launch_challenge.assert_not_called()
            for failed, error, rollback in (
                ('fetch_machines', 'fetching from database', False),
                ('create_challenge', 'creating challenge', False),
                ('launch_machines', 'launching challenge', True),
            ):
                with self.subTest(failed=failed):
                    effects.reset_mock()
                    operation = getattr(effects, failed)
                    operation.side_effect = RuntimeError('fixture failure')
                    try:
                        with self.assertRaisesRegex(ValueError, error):
                            warmup.warmup_challenge(9, 7, 'fixture-vpn', 'fixture-dmz')
                        effects.set_challenge_ready.assert_not_called()
                        self.assertEqual(effects.undo_launch_challenge.call_count, int(rollback))
                    finally:
                        operation.side_effect = None

    def test_provisioning_rollback_preserves_changed_or_student_owned_instances(self):
        with patch('heist.platform.challenges.teardown.teardown_challenge') as teardown:
            warmup.undo_launch_challenge(None, self.database)
            self.cursor.fetchone.side_effect = [None, (1,)]
            with self.assertRaises(RecoveryRequired):
                warmup.undo_launch_challenge(self.challenge, self.database)
            self.cursor.fetchone.side_effect = [None, None]
            warmup.undo_launch_challenge(self.challenge, self.database)
            teardown.assert_not_called()
            self.cursor.fetchone.side_effect = [(101,)]
            warmup.undo_launch_challenge(self.challenge, self.database)
        teardown.assert_called_once_with(101, expected_template_id=7)

    def test_vm_boot_order_waits_for_domain_controller_readiness_before_members(self):
        for roles in (('dc', 'member', 'none'), ('member', 'none'), ('none',)):
            with self.subTest(roles=roles):
                machines = {role: SimpleNamespace(id=index, template=SimpleNamespace(ad_role=role))
                            for index, role in enumerate(roles)}
                self.challenge.machines = machines
                steps = Mock()
                with patch.multiple(warmup, launch_vm_api_call=steps.start,
                                    wait_for_qemu_guest_agent=steps.agent, wait_for_ldap=steps.ldap):
                    warmup.launch_machines(self.challenge)
                actions = [(call[0], call.args[0].template.ad_role) for call in steps.mock_calls]
                first_wave = [role for role in roles if role != 'member']
                expected = [('start', role) for role in first_wave] + [('agent', role) for role in first_wave]
                if 'member' in roles:
                    if 'dc' in roles:
                        expected.append(('ldap', 'dc'))
                    expected.extend([('start', 'member'), ('agent', 'member')])
                self.assertEqual(actions, expected)

    def test_dnsmasq_configuration_binds_each_network_and_delegates_the_ad_zone(self):
        self.topology()
        with (
            patch.object(warmup, 'DNSMASQ_INSTANCES_DIR', str(self.directory)),
            patch.object(warmup, 'fallback_servers', return_value=()),
        ):
            warmup.configure_dnsmasq_instances(self.challenge)
        shared = self.challenge.networks[301]
        dc = shared.connections[(100000021, 301)]
        config = (self.directory / f'dnsmasq_{shared.host_device}.conf').read_text()
        self.assertIn(f'interface={shared.host_device}\n', config)
        self.assertIn(f'server=/example.invalid/{dc.client_ip}\n', config)
        self.assertNotIn('address=/example.invalid/', config)
        self.assertIn('service.invalid', config)
        self.assertIn(f'option:classless-static-route,0.0.0.0/0,{shared.router_ip}', config)
        internal = self.challenge.networks[302]
        isolated = (self.directory / f'dnsmasq_{internal.host_device}.conf').read_text()
        self.assertNotIn('classless-static-route', isolated)
