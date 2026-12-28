"""Template import exercises real metadata and guest files with fake VM boundaries."""
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from heist.infrastructure.proxmox.guest_agent import ExecResult, GuestAgentError
from heist.platform.images import import_templates as importer, provision
from tests.fixtures.instance import InstanceFixture
from tests.fixtures.postgres import requires_postgres


@requires_postgres
class TemplateImportDatabaseTests(InstanceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch.object(importer, 'PROXMOX_STORAGE_BASE_DIR', str(self.root)))
        self.linux_name = self.username + '-linux.ova'
        self.windows_name = self.username + '-windows.ova'
        self.events = Mock()
        self.pool = self.events.pool
        self.pool.allocate_ip.side_effect = ['10.32.0.10', '10.32.0.11']
        self.events.vm_is_stopped_api_call.side_effect = [False, True, True]
        self.enterContext(patch.object(importer.time, 'sleep'))
        self.enterContext(patch.object(provision, 'import_normalized', self.events.import_disk))
        for operation in (
            'add_network_device_api_call', 'initial_configuration_api_call', 'launch_vm_api_call',
            'install_wazuh_linux', 'install_wazuh_windows', 'shutdown_vm_api_call', 'vm_is_stopped_api_call',
            'detach_network_device_api_call', 'convert_vm_to_template_api_call',
        ):
            self.enterContext(patch.object(importer, operation, getattr(self.events, operation)))

    def machine(self, os_name, file):
        disk = self.sql("""INSERT INTO disk_files(user_id, display_name, proxmox_filename, guest_os)
                           VALUES (%s, %s, %s, %s) RETURNING id""", (self.user_id, os_name, file, os_name))[0][0]
        return self.sql("""INSERT INTO machine_templates(challenge_template_id, name, disk_file_id, cores, ram_gb)
                           VALUES (%s, %s, %s, 2, 3) RETURNING id""", (self.template, os_name, disk))[0][0]

    def ready(self):
        return self.sql('SELECT ready_to_launch FROM challenge_templates WHERE id=%s', (self.template,))[0][0]

    def import_challenge(self, **options):
        with closing(self.psycopg2.connect(**self.settings)) as connection:
            importer.import_machine_templates(self.template, connection, self.pool, **options)

    def test_import_publishes_only_after_guests_have_stopped_and_lost_temporary_nics(self):
        linux = self.machine('linux', self.linux_name)
        windows = self.machine('windows', self.windows_name)
        for file in (self.linux_name, self.windows_name):
            (self.root / file).touch()

        def before_publish(vmid):
            self.assertFalse(self.ready())
            self.events.detach_network_device_api_call.assert_any_call(vmid=vmid, nic='net30')
            self.pool.release_ip.assert_any_call(vmid)

        self.events.convert_vm_to_template_api_call.side_effect = before_publish
        self.import_challenge()
        self.assertTrue(self.ready())
        self.events.import_disk.assert_has_calls([
            call(str(self.root / self.linux_name), linux, importer.PROXMOX_IMAGE_STORAGE),
            call(str(self.root / self.windows_name), windows, importer.PROXMOX_IMAGE_STORAGE),
        ], any_order=True)
        for os_name, identifier in (('linux', linux), ('windows', windows)):
            install = getattr(self.events, 'install_wazuh_' + os_name).call_args.kwargs
            machine = install['machine_template']
            self.assertEqual((machine.id, machine.cores, machine.ram, machine.guest_os),
                             (identifier, 2, 3072, os_name))
        order = [event[0] for event in self.events.mock_calls]
        self.assertLess(order.index('launch_vm_api_call'), order.index('install_wazuh_linux'))
        self.assertLess(order.index('shutdown_vm_api_call'), order.index('detach_network_device_api_call'))

    def test_dry_publication_keeps_the_challenge_unavailable_for_the_caller(self):
        vmid = self.machine('linux', self.linux_name)
        (self.root / self.linux_name).touch()
        self.import_challenge(mark_ready=False)
        self.assertFalse(self.ready())
        self.events.convert_vm_to_template_api_call.assert_called_once_with(vmid)

    def test_empty_unknown_and_invalid_image_inputs_stop_before_native_work(self):
        with self.assertRaisesRegex(RuntimeError, 'needs a machine template'):
            self.import_challenge()
        with closing(self.psycopg2.connect(**self.settings)) as connection, self.assertRaisesRegex(RuntimeError, 'not found'):
            importer.import_machine_templates(-1, connection, self.pool)
        self.machine('linux', '../foreign.ova')
        (self.root / 'dir.ova').mkdir()
        (self.root / 'symlink.ova').symlink_to(self.root / 'absent.ova')
        for filename, message in (
            ('../foreign.ova', 'Invalid managed image filename'),
            ('file.qcow2', 'Invalid managed image filename'),
            ('absent.ova', 'does not exist'),
            ('dir.ova', 'is not a file'),
            ('symlink.ova', 'must not be symlinks'),
        ):
            with self.subTest(filename=filename):
                self.sql("UPDATE disk_files SET proxmox_filename=%s WHERE user_id=%s", (filename, self.user_id))
                with self.assertRaisesRegex(RuntimeError, message):
                    self.import_challenge()
        self.events.import_disk.assert_not_called()
        self.assertFalse(self.ready())

    def test_conversion_failure_leaves_the_challenge_unavailable_for_reconciliation(self):
        vmid = self.machine('linux', self.linux_name)
        (self.root / self.linux_name).touch()
        self.events.convert_vm_to_template_api_call.side_effect = OSError('fixture conversion error')
        with self.assertRaisesRegex(RuntimeError, 'fixture conversion error'):
            self.import_challenge()
        self.pool.release_ip.assert_called_once_with(vmid)
        self.assertFalse(self.ready())


def result(status=0, stdout='', stderr=''):
    return ExecResult(pid=1, exit_code=status, stdout=stdout, stderr=stderr, exited=True)


class TemplateImportGuestTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.machine = SimpleNamespace(id=102, guest_os='linux')
        self.challenge = SimpleNamespace(machine_templates={102: self.machine})
        self.sleep = self.enterContext(patch.object(importer.time, 'sleep'))

    def test_agent_file_copy_preserves_nested_paths_and_exact_bytes(self):
        root = self.root
        nested = root / 'config' / 'collection'
        nested.mkdir(parents=True)
        config = nested / 'settings.xml'
        config.write_bytes(b'\x00fixture\r\n')
        setup = root / 'setup_wazuh.ps1'
        setup.write_bytes(b'fixture script')
        (root / 'unrelated.txt').write_text('ignore')
        linux, windows = Mock(), Mock()
        importer._copy_agent_files_linux(linux, str(root), '/opt/agent', 102)
        importer._copy_agent_files_windows(windows, str(root), r'C:\Temp\agent', 103)
        linux.write_local_file.assert_has_calls([
            call(str(config), '/opt/agent/config/collection/settings.xml'),
            call(str(setup), '/opt/agent/setup_wazuh.ps1'),
        ])
        windows.write_file.assert_has_calls([
            call(r'C:\Temp\agent\config\collection\settings.xml', config.read_bytes()),
            call(r'C:\Temp\agent\setup_wazuh.ps1', setup.read_bytes()),
        ])
        self.assertIn(r'C:\Temp\agent\config\collection', windows.exec.call_args_list[0].args[0][-1])
        self.assertEqual(importer._collect_agent_files(str(root / 'empty')), [])

    def test_guest_agent_readiness_waits_and_uses_a_bounded_deadline(self):
        agent = Mock()
        for pings, clock, success in (([False, True], [0, 1], True), ([False], [0, 4], False)):
            with self.subTest(success=success), patch.object(importer.time, 'monotonic', side_effect=clock):
                agent.ping.side_effect = pings
                if success:
                    importer._wait_for_ga(agent, 102, 3, poll_interval=1)
                else:
                    with self.assertRaisesRegex(TimeoutError, 'VM 102'):
                        importer._wait_for_ga(agent, 102, 3)
        self.sleep.assert_called_once_with(1)

    def agent(self):
        factory = self.enterContext(patch.object(importer, 'GuestAgent', return_value=MagicMock()))
        agent = factory.return_value.__enter__.return_value
        agent.ping.return_value = True
        return factory, agent

    def test_linux_install_waits_for_flag_and_successful_active_timer(self):
        factory, agent = self.agent()
        agent.exec.side_effect = [
            result(1, stderr='existing address'), result(), GuestAgentError('starting'),
            result(), result(1, 'active'), result(1), result(0, 'active'), result(), result(0, 'active'),
        ]
        with patch.object(importer, '_LINUX_AGENT_CONFIG_DIR', str(self.root)):
            importer.install_wazuh_linux(self.machine, '10.32.0.10')
        factory.assert_called_once_with(vmid=102)
        self.assertIn('10.32.0.10/20', agent.exec.call_args_list[0].args[0])
        self.assertIn('--install', agent.exec.call_args_list[1].args[0])
        self.assertEqual(self.sleep.call_args_list, [call(10), call(10), call(10), call(15)])

    def test_windows_install_probes_flag_after_transient_errors(self):
        factory, agent = self.agent()
        agent.exec.side_effect = [
            result(1, stderr='existing address'), result(), GuestAgentError('starting'),
            OSError('transport reset'), result(1), result(),
        ]
        with patch.object(importer, '_WINDOWS_AGENT_CONFIG_DIR', str(self.root)):
            importer.install_wazuh_windows(self.machine, '10.32.0.11')
        factory.assert_called_once_with(vmid=102, windows=True)
        self.assertIn('10.32.0.11', agent.exec.call_args_list[0].args[0][-1])
        self.assertIn('--install', agent.exec.call_args_list[1].args[0])
        self.assertIn('Test-Path', agent.exec.call_args.args[0][-1])
        self.assertEqual(self.sleep.call_args_list, [call(15)] * 4)

    def test_guest_install_failures_do_not_poll_and_readiness_errors_time_out(self):
        for family in ('linux', 'windows'):
            with self.subTest(family=family), patch.object(importer, 'GuestAgent', return_value=MagicMock()) as factory:
                agent = factory.return_value.__enter__.return_value
                agent.ping.return_value = True
                agent.exec.side_effect = [result(), result(5, stderr='install failed')]
                install = getattr(importer, 'install_wazuh_' + family)
                with patch.multiple(importer, _LINUX_AGENT_CONFIG_DIR=str(self.root), _WINDOWS_AGENT_CONFIG_DIR=str(self.root)):
                    with self.assertRaisesRegex(RuntimeError, r'VM 102 \(exit=5\)'):
                        install(self.machine, '10.32.0.10')
                    self.assertEqual(agent.exec.call_count, 2)
                    agent.exec.side_effect = [result(), result(), OSError('fixture probe failure')]
                    with patch.object(importer.time, 'monotonic', side_effect=[0, 0, 1, 1, 10]):
                        with self.assertRaisesRegex(TimeoutError, 'VM 102'):
                            install(self.machine, '10.32.0.10', timeout=2)

    def test_failed_allocation_never_attaches_nic_and_ambiguous_shutdown_keeps_lease(self):
        pool = Mock()
        for allocation, timeout, message in (
            (None, False, 'Could not allocate'),
            ('10.32.0.10', True, 'did not stop'),
        ):
            pool.allocate_ip.return_value = allocation
            events = Mock()
            events.vm_is_stopped_api_call.return_value = False
            patches = {name: getattr(events, name) for name in (
                'add_network_device_api_call', 'initial_configuration_api_call', 'launch_vm_api_call',
                'install_wazuh_linux', 'shutdown_vm_api_call', 'vm_is_stopped_api_call', 'detach_network_device_api_call',
            )}
            with self.subTest(timeout=timeout), patch.multiple(importer, **patches), patch.object(importer.time, 'time', side_effect=[0, 1, 2, 901]):
                with self.assertRaisesRegex(RuntimeError, message):
                    importer.configure_vms(self.challenge, pool)
            self.assertEqual(events.add_network_device_api_call.called, bool(allocation))
            events.detach_network_device_api_call.assert_not_called()
        pool.release_ip.assert_not_called()
