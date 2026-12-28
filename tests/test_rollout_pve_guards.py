"""Rollout guards exercise inventory and readiness without touching a host."""
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from psycopg2 import OperationalError

from heist.rollout.pve import PVE
from heist.rollout.template_checkpoint import identity


class PVEGuardTests(unittest.TestCase):
    def setUp(self):
        self.adapter = PVE.__new__(PVE)
        self.adapter.node = 'fixture-node'
        self.vms = {
            role: SimpleNamespace(vmid=vmid, ssh=Mock())
            for vmid, role in enumerate(('database', 'monitoring', 'web'), start=100)
        }
        self.adapter.config = SimpleNamespace(
            timeout=5, vm=self.vms.__getitem__, vms=tuple(self.vms.values())
        )
        self.adapter.database = Mock()
        self.connection = MagicMock()
        self.adapter.database.connect.return_value = self.connection
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.adapter.command = Mock()
        self.adapter.request = Mock()
        self.adapter.is_running = Mock(return_value=False)

    def test_wait_retries_transient_failures_and_returns_operation_result(self):
        operation = Mock(side_effect=[OSError(), RuntimeError(), subprocess.TimeoutExpired('fixture', 5), 'ready'])
        with (
            patch('heist.rollout.pve.time.monotonic', side_effect=[10, 11, 12, 14]),
            patch('heist.rollout.pve.time.sleep') as sleep,
        ):
            self.assertEqual(self.adapter.wait(operation, 'fixture operation'), 'ready')
        self.assertEqual(sleep.call_args_list, [call(2)] * 3)

    def test_wait_stops_at_deadline(self):
        with (
            patch('heist.rollout.pve.time.monotonic', side_effect=[10, 15]),
            patch('heist.rollout.pve.time.sleep') as sleep,
            self.assertRaisesRegex(RuntimeError, 'Timed out waiting for fixture operation'),
        ):
            self.adapter.wait(Mock(side_effect=OSError()), 'fixture operation')
        sleep.assert_not_called()

    def test_start_vms_only_starts_stopped_vms_before_checking_database(self):
        events = []
        self.adapter.is_running.side_effect = [True, False, False]
        self.adapter.command.side_effect = lambda arguments, **options: events.append(tuple(arguments))
        for role, vm in self.vms.items():
            vm.ssh.run.side_effect = lambda *args, role=role, **options: events.append(role)
        self.adapter.database_ready = Mock(side_effect=lambda: events.append('query'))
        self.adapter.start_vms()
        self.assertEqual(events, [
            'database', ('qm', 'start', 101), 'monitoring', ('qm', 'start', 102), 'web', 'query'
        ])

    def test_database_ready_checks_result_and_closes_connection(self):
        self.cursor.fetchone.return_value = (1,)
        self.adapter.database_ready()
        self.cursor.execute.assert_called_once_with('SELECT 1')
        self.connection.close.assert_called_once_with()
        self.cursor.fetchone.return_value = None
        with self.assertRaisesRegex(RuntimeError, 'Database is not ready'):
            self.adapter.database_ready()
        self.assertEqual(self.connection.close.call_count, 2)

    def test_database_connection_failure_is_retryable(self):
        self.adapter.database.connect.side_effect = OperationalError('fixture connection')
        with self.assertRaisesRegex(RuntimeError, 'Database connection is not ready') as failure:
            self.adapter.database_ready()
        self.assertIsInstance(failure.exception.__cause__, OperationalError)

    def test_catalogue_records_inactive_missing_templates_and_uses_registered_vms(self):
        self.cursor.fetchall.return_value = [(200, True), (201, False)]
        self.adapter.request.return_value = [{'vmid': 200}, {'vmid': 300}]
        configuration = {
            'name': 'fixture-template', 'template': '1',
            'smbios1': 'uuid=5898f7b2-d8bd-42e0-a43e-d90f0f7d19b6',
        }
        self.adapter.template_configuration = Mock(return_value=configuration)
        self.assertEqual(self.adapter.template_catalogue(), {
            '200': identity(configuration), '201': {'absent': True},
        })
        self.adapter.request.assert_called_once_with('GET', '/nodes/fixture-node/qemu', None)
        self.assertEqual(self.adapter.template_configuration.call_args.args[0].vmid, 200)

    def test_catalogue_rejects_unconfirmed_inventory(self):
        for inventory in ({}, [200], [{'vmid': '200'}], [{'vmid': True}]):
            with self.subTest(inventory=inventory):
                self.adapter.request.return_value = inventory
                with self.assertRaisesRegex(RuntimeError, 'inventory was not confirmed'):
                    self.adapter.template_catalogue()
        self.adapter.is_running.assert_not_called()

    def test_catalogue_rejects_unsafe_template_states_before_reading_configuration(self):
        self.adapter.template_configuration = Mock()
        self.adapter.request.return_value = [{'vmid': 200}]
        for identifier, running, message in (
            (100, False, 'overlaps infrastructure'),
            (201, False, 'missing a template VM'),
            (200, True, 'must be stopped'),
        ):
            with self.subTest(identifier=identifier):
                self.cursor.fetchall.return_value = [(identifier, True)]
                self.adapter.is_running.return_value = running
                with self.assertRaisesRegex(RuntimeError, message):
                    self.adapter.template_catalogue()
        self.adapter.template_configuration.assert_not_called()

    def test_idle_guard_checks_state_and_pending_work_before_rollout(self):
        for allow_ready, keep_instances, results, expected_query in (
            (True, True, [(0,), (False,)], "NOT IN ('READY','ACTIVE')"),
            (True, False, [(0,), (0,), (True,), (0,)], "<>'READY'"),
            (False, False, [(0,), (0,), (False,)], 'SELECT count(*) FROM challenges'),
        ):
            with self.subTest(allow_ready=allow_ready, keep_instances=keep_instances):
                self.cursor.execute.reset_mock()
                self.cursor.fetchone.side_effect = results
                self.adapter.assert_idle(allow_ready=allow_ready, keep_instances=keep_instances)
                queries = [item.args[0] for item in self.cursor.execute.call_args_list]
                self.assertIn(expected_query, queries[int(not keep_instances)])

    def test_idle_guard_rejects_live_users_transitional_instances_and_pending_requests(self):
        for results, message in (
            ([(1,)], 'active challenges'),
            ([(0,), (1,)], 'provisioning/teardown'),
            ([(0,), (0,), (True,), (1,)], 'administrator requests'),
        ):
            with self.subTest(message=message):
                self.cursor.fetchone.side_effect = results
                with self.assertRaisesRegex(RuntimeError, message):
                    self.adapter.assert_idle(allow_ready=True)
