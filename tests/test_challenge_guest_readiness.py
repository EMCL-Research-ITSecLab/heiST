"""Check guest readiness, DNS process state and monitoring enrollment outcomes."""
from contextlib import nullcontext
from pathlib import Path
import tempfile
import traceback
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from heist.platform.challenges import warmup


class FakeClock:
    def __init__(self):
        self.now = 10

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, seconds):
        self.now += seconds


class ChallengeGuestReadinessTests(unittest.TestCase):
    def setUp(self):
        template = SimpleNamespace(id=7, ad_role='dc', guest_os='windows')
        self.challenge = SimpleNamespace(id=101, template=template, networks={}, machines={})
        self.machine = SimpleNamespace(id=100000021, template=template, challenge=self.challenge,
                                       connections={0: SimpleNamespace(client_ip='192.0.2.21'),
                                                    1: SimpleNamespace(client_ip='192.0.2.22')})
        self.challenge.machines[self.machine.id] = self.machine

    def test_guest_agent_wait_returns_after_ping_or_raises_at_the_deadline(self):
        for available in (True, False):
            with (
                self.subTest(available=available),
                patch.object(warmup, 'time', FakeClock()),
                patch.object(warmup, 'GuestAgent') as factory,
                patch.object(warmup, 'launch_timing_logger') as timing,
            ):
                agent = factory.return_value.__enter__.return_value
                agent.ping.side_effect = [False, available]
                if available:
                    self.assertTrue(warmup.wait_for_qemu_guest_agent(self.machine, timeout=10))
                    timing.assert_called_once()
                else:
                    with self.assertRaisesRegex(TimeoutError, 'Guest Agent timeout'):
                        warmup.wait_for_qemu_guest_agent(self.machine, timeout=10)
                    timing.assert_not_called()
                self.assertEqual(agent.ping.call_count, 2)

    def test_ldap_uses_assigned_guest_addresses_and_includes_readiness_on_timeout(self):
        with patch.object(warmup, 'time', FakeClock()):
            with patch.object(warmup.socket, 'create_connection', side_effect=[
                OSError('fixture not ready'), nullcontext(),
            ]) as connect:
                self.assertIsNone(warmup.wait_for_ldap(self.machine, timeout=10))
                self.assertEqual([call.args[0] for call in connect.call_args_list],
                                 [('192.0.2.21', 389), ('192.0.2.22', 389)])
            with (
                patch.object(warmup.socket, 'create_connection', side_effect=OSError('fixture not ready')) as connect,
                patch.object(warmup, '_describe_guest_network_state', return_value='ldap_listening=False'),
                self.assertRaisesRegex(TimeoutError, 'ldap_listening=False'),
            ):
                warmup.wait_for_ldap(self.machine, timeout=10, interval=1)
            self.assertEqual(connect.call_count, 20)
        self.machine.connections = {}
        with self.assertRaisesRegex(RuntimeError, 'no network connections'):
            warmup.wait_for_ldap(self.machine)

    def test_network_readiness_reloads_only_between_failed_attempts(self):
        self.challenge.networks[31] = SimpleNamespace(host_device='vrt0000651')
        for probes, error, reloads in (([False, False, True], None, 1),
                                       ([False] * 4, TimeoutError, 1), ([True], None, 0)):
            with self.subTest(probes=probes):
                exists = Mock(side_effect=probes)
                with (
                    patch.object(warmup, 'time', FakeClock()),
                    patch.object(warmup, 'os', SimpleNamespace(path=SimpleNamespace(exists=exists))),
                    patch.object(warmup, 'reload_network_api_call') as reload,
                ):
                    if error:
                        with self.assertRaisesRegex(error, 'networks to be up'):
                            warmup.wait_for_networks_to_be_up(self.challenge, try_timeout=0.15, max_tries=2)
                    else:
                        warmup.wait_for_networks_to_be_up(self.challenge, try_timeout=0.15, max_tries=2)
                self.assertEqual(reload.call_count, reloads)
                exists.assert_called_with('/sys/class/net/vrt0000651')

    def test_dnsmasq_retries_only_the_isolated_network_and_surfaces_the_last_failure(self):
        network = SimpleNamespace(id=31, host_device='vrt0000651')
        failed = SimpleNamespace(returncode=1, stderr='', stdout='fixture failure')
        success = SimpleNamespace(returncode=0)
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(warmup, 'DNSMASQ_INSTANCES_DIR', temporary),
            patch.object(warmup.time, 'sleep'),
            patch('heist.infrastructure.network.dnsmasq_process.start', side_effect=[failed, success, failed]) as start,
        ):
            warmup.start_dnsmasq_process(network, attempts=2)
            with self.assertRaisesRegex(RuntimeError, 'fixture failure'):
                warmup.start_dnsmasq_process(network, attempts=1)
            expected = f'--pid-file={Path(temporary) / "dnsmasq_vrt0000651.pid"}'
            self.assertTrue(all(expected in call.args[0] for call in start.call_args_list))

    def test_enrollment_failures_keep_credentials_out_of_reported_exceptions(self):
        for configure in (warmup.configure_ipv6_and_wazuh_linux, warmup.configure_ipv6_and_wazuh_windows):
            with (
                self.subTest(configure=configure.__name__),
                patch.object(warmup, 'GuestAgent') as factory,
                patch.object(warmup, 'prepare_monitoring_network', return_value='fixture-if'),
                patch.object(warmup, 'persist_monitoring_network'),
                patch.object(warmup, 'hide_windows_last_logged_on_user'),
            ):
                agent = factory.return_value.__enter__.return_value
                agent.exec.side_effect = [SimpleNamespace(exit_code=0), warmup.GuestAgentError('fixture credential')]
                with self.assertRaisesRegex(RuntimeError, 'GuestAgentError') as error:
                    configure(self.machine)
                formatted = ''.join(traceback.format_exception(error.exception))
                self.assertNotIn('fixture credential', formatted)

    def test_linux_monitoring_requires_stopped_previous_agent_and_healthy_enrollment(self):
        active = SimpleNamespace(stdout='active\n')
        inactive = SimpleNamespace(stdout='failed')
        for response, error in (
            ([None], 'Could not stop'), ([active, None], 'enrollment failed'),
            ([active, active, None], 'did not become active'), ([active, active, inactive], 'did not become active'),
            ([active, active, active], None),
        ):
            with (
                self.subTest(error=error),
                patch.object(warmup, 'GuestAgent') as factory,
                patch.object(warmup, 'prepare_monitoring_network', return_value='fixture-if'),
                patch.object(warmup, 'persist_monitoring_network') as persist,
                patch.object(warmup, 'WAZUH_ENROLLMENT_PASSWORD', 'fixture credential'),
                patch.object(warmup, 'launch_timing_logger') as timing,
            ):
                agent = factory.return_value.__enter__.return_value
                agent.exec.side_effect = response
                if error:
                    with self.assertRaisesRegex(RuntimeError, error):
                        warmup.configure_ipv6_and_wazuh_linux(self.machine)
                    timing.assert_not_called()
                else:
                    warmup.configure_ipv6_and_wazuh_linux(self.machine)
                    timing.assert_called_once()
                    self.assertEqual(agent.exec.call_args.args[0], ['systemctl', 'is-active', 'wazuh-agent'])
                persist.assert_called_once_with(agent, warmup.vmid_to_ipv6(self.machine.id),
                                                'fd12:3456:789a:1::1', 'fixture-if')

    def test_windows_enrollment_ignores_sensitive_stderr_and_checks_each_operation(self):
        ready = SimpleNamespace(exit_code=0, stderr='')
        failed = SimpleNamespace(exit_code=9, stderr='private fixture credential')
        with (
            patch.object(warmup, 'GuestAgent') as factory,
            patch.object(warmup, 'hide_windows_last_logged_on_user') as privacy,
            patch.object(warmup, 'WAZUH_ENROLLMENT_PASSWORD', 'fixture credential'),
            patch.object(warmup, 'launch_timing_logger') as timing,
        ):
            agent = factory.return_value.__enter__.return_value
            agent.exec.side_effect = [ready, failed]
            with self.assertRaisesRegex(RuntimeError, 'register failed.*exit=9') as error:
                warmup.configure_ipv6_and_wazuh_windows(self.machine)
            self.assertNotIn('private fixture credential', str(error.exception))
            privacy.assert_called_once_with(agent, self.machine.id)
            timing.assert_not_called()
            agent.exec.side_effect = [failed]
            with self.assertRaisesRegex(RuntimeError, 'IPv6 config failed'):
                warmup.configure_ipv6_and_wazuh_windows(self.machine)
            agent.exec.side_effect = [ready, ready]
            warmup.configure_ipv6_and_wazuh_windows(self.machine)
            timing.assert_called_once()

    def test_parallel_monitoring_configuration_propagates_one_guest_failure(self):
        linux = SimpleNamespace(id=100000022, template=SimpleNamespace(guest_os='linux'))
        self.challenge.machines[linux.id] = linux
        with (
            patch.object(warmup, 'configure_ipv6_and_wazuh_windows') as windows,
            patch.object(warmup, 'configure_ipv6_and_wazuh_linux') as configure,
        ):
            warmup.configure_wazuh_for_challenge(self.challenge)
            windows.assert_called_once()
            configure.assert_called_once()
            configure.side_effect = RuntimeError('fixture guest failed')
            with self.assertRaisesRegex(RuntimeError, 'fixture guest failed'):
                warmup.configure_wazuh_for_challenge(self.challenge)
