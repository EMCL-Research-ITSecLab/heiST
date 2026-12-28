"""Hydrate challenge connectivity from PostgreSQL and verify scoped side effects."""
from contextlib import closing, redirect_stdout
from io import StringIO
from types import SimpleNamespace
import subprocess
import unittest
from unittest.mock import MagicMock, call, patch

from heist.infrastructure.proxmox.guest_agent import ExecResult, GuestAgentError
from heist.platform.challenges import launch
from heist.platform.models import Challenge, ChallengeTemplate
from tests.fixtures.instance import InstanceFixture
from tests.fixtures.postgres import requires_postgres


@requires_postgres
class LaunchNetworkDatabaseTests(InstanceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(redirect_stdout(StringIO()))
        self.connection = self.enterContext(closing(self.psycopg2.connect(**self.settings)))
        self.challenge = Challenge(self.instance, ChallengeTemplate(self.template), self.subnet)

    def test_only_dmz_networks_get_nat_and_only_accessible_networks_get_student_routes(self):
        disk = self.sql("""INSERT INTO disk_files(user_id, display_name, proxmox_filename, guest_os)
                           VALUES (%s, 'fixture', %s, 'windows') RETURNING id""",
                        (self.user_id, self.username + '.ova'))[0][0]
        template = self.sql("""INSERT INTO machine_templates(challenge_template_id, name, disk_file_id, cores, ram_gb)
                               VALUES (%s, 'fixture', %s, 2, 4) RETURNING id""", (self.template, disk))[0][0]
        machine = self.sql("INSERT INTO machines(machine_template_id,challenge_id) VALUES (%s,%s) RETURNING id",
                           (template, self.instance))[0][0]
        for name, accessible, is_dmz, subnet, ip, mac in (
            ('entry', True, False, '10.137.0.0/24', '10.137.0.12', '02:aa:bb:00:00:12'),
            ('dmz', False, True, '10.137.1.0/24', '10.137.1.12', '02:aa:bb:00:01:12'),
        ):
            network_type = self.sql("""INSERT INTO network_templates(challenge_template_id, name, accessible, is_dmz)
                                      VALUES (%s, %s, %s, %s) RETURNING id""",
                                   (self.template, name, accessible, is_dmz))[0][0]
            net = self.sql("""INSERT INTO networks(network_template_id, challenge_id, subnet, host_device)
                              VALUES (%s,%s,%s,%s) RETURNING id""",
                           (network_type, self.instance, subnet, 'vrt-' + name))[0][0]
            self.sql("""INSERT INTO network_connections(machine_id, network_id, client_ip, client_mac)
                        VALUES (%s,%s,%s,%s)""", (machine, net, ip, mac))
        launch.fetch_machines(self.challenge, self.connection)
        launch.fetch_networks_and_connections(self.challenge, self.connection)
        networks = {net.host_device: net for net in self.challenge.networks.values()}
        self.assertEqual(self.challenge.machines[machine].template.guest_os, 'windows')
        self.assertFalse(networks['vrt-entry'].is_dmz)
        self.assertTrue(networks['vrt-dmz'].is_dmz)
        self.assertTrue(networks['vrt-dmz'].template.is_dmz)

        vpn_ip = '10.64.0.22'
        with (
            patch.object(launch.subprocess, 'run') as command,
            patch.object(launch, 'install_network_input_filter') as protected,
            patch.object(launch, 'install_user_dns_filter') as allow_dns,
            patch.object(launch, 'remove_user_dns_filter') as deny_dns,
        ):
            launch.add_iptables_rules(self.challenge, vpn_ip, 'sensor-vpn', 'sensor-dmz')
        protected.assert_has_calls([
            call('vrt-entry', networks['vrt-entry'].router_ip),
            call('vrt-dmz', networks['vrt-dmz'].router_ip),
        ], any_order=True)
        allow_dns.assert_called_once_with('vrt-entry', networks['vrt-entry'].router_ip, vpn_ip)
        deny_dns.assert_called_once_with('vrt-dmz')
        commands = [entry.args[0] for entry in command.call_args_list]
        vpn_rules = [argv for argv in commands if 'tun0' in argv and '-A' in argv]
        self.assertEqual(len(vpn_rules), 2)
        self.assertTrue(all(vpn_ip in argv and '10.137.0.12' in argv and 'vrt-dmz' not in argv for argv in vpn_rules))
        nat, = [argv for argv in commands if 'MASQUERADE' in argv]
        self.assertIn('10.137.1.0/24', nat)
        self.assertNotIn('10.137.0.0/24', nat)
        self.assertEqual(sum(argv[-1] == 'sensor-dmz' for argv in commands), 2)

        with (
            patch.object(launch, 'add_user_route') as route,
            patch.object(launch, 'stop_dnsmasq_process') as stop,
            patch.object(launch, 'start_dnsmasq_process') as start,
        ):
            routes = launch.start_dnsmasq_instances(self.challenge, vpn_ip)
        entry = networks['vrt-entry']
        self.assertEqual(routes[machine].network, entry)
        self.assertEqual(route.call_args.args[1:], (machine, vpn_ip, entry.router_ip))
        self.assertEqual(route.call_count, 1)
        self.assertEqual(stop.call_count, 2)
        start.assert_has_calls([call(entry), call(networks['vrt-dmz'])], any_order=True)

    def test_launch_identity_clearly_reports_missing_users_and_unassigned_vpn(self):
        for fetch, error in (
            (launch.fetch_user_vpn_ip, 'User VPN IP not found'),
            (launch.fetch_user_email, 'User email not found'),
            (launch.fetch_user_unique_id, 'User not found'),
        ):
            with self.subTest(fetch=fetch.__name__), self.assertRaisesRegex(ValueError, error):
                fetch(-1, self.connection)
        self.sql('UPDATE users SET vpn_static_ip=NULL WHERE id=%s', (self.user_id,))
        with self.assertRaisesRegex(ValueError, 'User VPN IP not found'):
            launch.fetch_user_vpn_ip(self.user_id, self.connection)
        self.sql("UPDATE users SET vpn_static_ip='10.64.0.22' WHERE id=%s", (self.user_id,))
        self.assertEqual(launch.fetch_user_vpn_ip(self.user_id, self.connection), '10.64.0.22')
        self.assertEqual(launch.fetch_user_email(self.user_id, self.connection), self.username + '@example.invalid')
        self.assertRegex(launch.fetch_user_unique_id(self.user_id, self.connection), r'[a-f0-9]{64}')


class LaunchGuestTests(unittest.TestCase):
    def setUp(self):
        self.output = StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.factory = self.enterContext(patch.object(launch, 'GuestAgent', return_value=MagicMock()))
        self.agent = self.factory.return_value.__enter__.return_value
        self.agent.exec.return_value = ExecResult(pid=1, exit_code=0, exited=True)
        self.timing = self.enterContext(patch.object(launch, 'launch_timing_logger'))

    def test_flag_writer_applies_system_only_permissions_in_both_guest_families(self):
        for family in ('linux', 'WINDOWS'):
            windows = family == 'WINDOWS'
            with self.subTest(family=family):
                self.agent.reset_mock()
                path = launch.get_flag_path(family, 3)
                launch.write_user_specific_flags_to_vm(102, [{'path': path, 'flag': 'fixture-flag'}], family)
                self.factory.assert_called_with(vmid=102, windows=windows)
                self.agent.write_file.assert_called_once_with(path, 'fixture-flag\n', unix_mode=None if windows else 0o600)
                if windows:
                    self.agent.exec.assert_called_once_with(
                        ['icacls', path, '/inheritance:r', '/grant', '*S-1-5-32-544:F', '*S-1-5-18:F'], timeout=30
                    )
                else:
                    self.agent.exec.assert_not_called()
        self.assertNotIn('fixture-flag', self.output.getvalue())

    def test_permission_and_transport_failures_are_reported(self):
        flags = [{'path': 'flag.txt', 'flag': 'fixture'}]
        self.agent.exec.return_value = ExecResult(pid=1, exit_code=5, stderr='permission fixture', exited=True)
        with self.assertRaisesRegex(RuntimeError, r'icacls failed.*exit=5'):
            launch.write_user_specific_flags_to_vm(102, flags, 'windows')
        self.agent.write_file.side_effect = GuestAgentError('unreachable')
        with self.assertRaisesRegex(RuntimeError, 'Guest agent error while writing flags'):
            launch.write_user_specific_flags_to_vm(102, flags)
        self.timing.assert_not_called()

    def test_dhcp_renew_only_runs_on_windows_and_recovers_from_release_error(self):
        challenge = SimpleNamespace(id=1, machines={
            index: SimpleNamespace(id=index, template=SimpleNamespace(guest_os=os_name))
            for index, os_name in enumerate(('linux', 'WINDOWS', None), start=100)
        })
        self.agent.exec.side_effect = [ExecResult(pid=1, exit_code=1), ExecResult(pid=2, exit_code=0)]
        launch.force_dhcp_renew_on_windows_machines(challenge)
        self.factory.assert_called_once_with(vmid=101, windows=True)
        self.agent.exec.assert_has_calls([
            call(['ipconfig', '/release'], capture_output=True, timeout=30),
            call(['ipconfig', '/renew'], capture_output=True, timeout=30),
        ])
        self.agent.exec.side_effect = GuestAgentError('unreachable')
        launch._force_dhcp_renew_on_vm(101)
        self.assertIn('Guest agent error forcing DHCP renew', self.output.getvalue())

    def test_firewall_install_failure_stops_before_other_commands(self):
        network = SimpleNamespace(id=1, host_device='vrt-entry', router_ip='10.137.0.1')
        challenge = SimpleNamespace(id=5, networks={1: network})
        with (
            patch.object(launch.subprocess, 'run') as run,
            patch.object(launch, 'install_network_input_filter', side_effect=subprocess.CalledProcessError(1, 'fixture')),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            launch.add_iptables_rules(challenge, '10.64.0.22', 'sensor-vpn', 'sensor-dmz')
        self.assertEqual(run.call_count, 3)
        self.assertEqual(run.call_args.args[0][:3], ['iptables', '-A', 'FORWARD'])
