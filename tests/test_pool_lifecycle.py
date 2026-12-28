"""Verify pool admission, forecasting and cleanup without starting real workers."""
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from heist.platform.jobs.journal import RecoveryRequired
from heist.platform.pools import manager
from tests.fixtures.postgres import DatabaseFixture, requires_postgres


class PoolLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.pool = manager.PoolManager(check_interval_seconds=3)
        self.database = MagicMock()
        self.cursor = self.database.cursor.return_value.__enter__.return_value

    def test_pool_start_runs_recovery_before_starting_the_loop(self):
        observer = Mock()
        with (
            patch.object(self.pool, 'cleanup_leftover_from_crashed_processes', observer.recover),
            patch.object(manager.threading, 'Thread', observer.thread),
        ):
            self.pool.start()
        self.assertEqual([call[0] for call in observer.mock_calls], ['recover', 'thread', 'thread().start'])
        self.assertEqual(observer.thread.call_args.kwargs, {
            'target': self.pool.pool_manager_loop, 'daemon': True, 'name': 'pool-manager-loop',
        })

    def test_monitoring_and_cleanup_must_both_be_ready(self):
        passed = SimpleNamespace(returncode=0, stdout='status: running\n', stderr='')
        stopped = SimpleNamespace(returncode=0, stdout='status: stopped\n', stderr='')
        absent = SimpleNamespace(returncode=1, stdout='', stderr='fixture missing')
        for responses, receipt, ready in (
            ([absent], True, False), ([passed, absent], True, False),
            ([passed, stopped], True, False), ([OSError('fixture I/O failure')], True, False),
            ([passed, passed], False, False), ([passed, passed], True, True),
        ):
            with (
                self.subTest(responses=responses, receipt=receipt),
                patch.object(manager.subprocess, 'run', side_effect=responses) as shell,
                patch.object(manager, 'cleanup_is_complete', return_value=receipt) as cleanup,
                patch.object(manager.traceback, 'print_exc'),
            ):
                self.assertIs(manager.system_is_ready_for_warmup(), ready)
                self.assertEqual(shell.call_args_list[0].args[0], ['ip', 'link', 'show', manager.WAZUH_NETWORK_DEVICE])
                if responses == [passed, passed]:
                    cleanup.assert_called_once_with(manager.CLEANUP_COMPLETE_FILE_PATH)
                else:
                    cleanup.assert_not_called()

    def test_loop_joins_both_workers_and_still_delays_after_a_failure(self):
        for error in (None, RuntimeError('fixture worker could not start')):
            with self.subTest(error=error):
                thread = Mock()
                thread.start.side_effect = error
                with (
                    patch.object(manager.threading, 'Thread', return_value=thread) as factory,
                    patch.object(manager.time, 'sleep', side_effect=KeyboardInterrupt) as sleep,
                    patch.object(manager.traceback, 'print_exc') as log,
                    self.assertRaises(KeyboardInterrupt),
                ):
                    self.pool.pool_manager_loop()
                self.assertEqual([call.kwargs['target'] for call in factory.call_args_list],
                                 [self.pool.check_and_maintain_pool, self.pool.teardown_expired_challenges])
                self.assertEqual(thread.join.call_count, 0 if error else 2)
                self.assertEqual(log.call_count, int(error is not None))
                sleep.assert_called_once_with(3)

    def test_worker_bookkeeping_is_unwound_after_success_or_failure(self):
        operations = (
            ('managed_warmup', 'warmup_challenge_backend', self.pool.running_warmups, (7,)),
            ('managed_teardown', 'teardown_challenge_backend', self.pool.running_teardowns, (7, 101)),
        )
        for operation, boundary, active, arguments in operations:
            for fail in (False, True):
                with self.subTest(operation=operation, fail=fail):
                    def run(*args, **kwargs):
                        self.assertEqual(list(active.values()), [7])
                        if fail:
                            raise RuntimeError('fixture native failure')

                    with (
                        patch.object(manager, 'template_guard', return_value=nullcontext()) as guard,
                        patch.object(manager, boundary, side_effect=run) as native,
                        patch.object(manager.traceback, 'print_exc') as log,
                    ):
                        getattr(self.pool, operation)(*arguments)
                    guard.assert_called_once_with(7, shared=True)
                    native.assert_called_once()
                    self.assertEqual(active, {})
                    self.assertEqual(log.call_count, int(fail))

    def test_forecast_clamps_defaults_and_interpolates_between_adjacent_rules(self):
        now = datetime(2026, 12, 1, 12)
        future, past = now + timedelta(hours=1), now - timedelta(hours=1)
        clock = SimpleNamespace(datetime=SimpleNamespace(now=lambda: now))
        for later, earlier, forecast in (
            (None, None, 0), ((future, 8), None, 8), (None, (past, 7), 7),
            ((future, 10), (past, 5), 8), ((past, 9), (past, 6), 6),
        ):
            with self.subTest(later=later, earlier=earlier), patch.object(manager, 'datetime', clock):
                self.cursor.fetchone.side_effect = [later, earlier]
                self.assertEqual(self.pool.forecast_pool_size(self.database, 7), forecast)
        with patch.object(self.pool, 'forecast_pool_size') as forecast:
            self.cursor.fetchone.side_effect = [(0,), None, None]
            forecast.side_effect = [50, 0]
            self.assertEqual(self.pool.get_target_pool_size(self.database, 7), 0)
            self.assertEqual(self.pool.get_target_pool_size(self.database, 7), 10)
            self.assertEqual(self.pool.get_target_pool_size(self.database, 7), 6)
            self.assertEqual(forecast.call_count, 2)

    def test_restart_recovers_claimed_teardowns_and_refuses_interrupted_provisioning(self):
        self.cursor.fetchone.side_effect = [(1,), (0,)]
        self.cursor.fetchall.return_value = [(101,), (102,)]
        with (
            patch.object(manager, 'db_connection_context', side_effect=lambda: nullcontext(self.database)),
            patch.object(manager, 'teardown_challenge_backend') as teardown,
        ):
            with self.assertRaises(RecoveryRequired):
                self.pool.cleanup_leftover_from_crashed_processes()
            teardown.assert_not_called()
            self.pool.cleanup_leftover_from_crashed_processes()
        self.assertEqual([call.args for call in teardown.call_args_list], [(101,), (102,)])

    def test_module_waits_for_monitoring_before_starting_background_work(self):
        self.cursor.fetchone.return_value = (0,)
        self.cursor.fetchall.return_value = []
        network = SimpleNamespace(returncode=0, stdout='', stderr='')
        offline = SimpleNamespace(returncode=0, stdout='status: stopped', stderr='')
        online = SimpleNamespace(returncode=0, stdout='status: running', stderr='')
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.dict(manager.os.environ, {'POOL_MANAGER_LOGGING_DIR': str(Path(temporary) / 'logs')}),
            patch('heist.environment.load_backend_env'),
            patch('heist.runtime.cleanup_is_complete', return_value=True),
            patch('heist.infrastructure.database.db_connection_context', side_effect=lambda: nullcontext(self.database)),
            patch.object(manager.subprocess, 'run', side_effect=[network, offline, network, online]),
            patch.object(manager.time, 'sleep') as sleep,
            patch.object(manager.threading, 'Thread') as thread,
            patch.object(manager.threading, 'Event') as event,
        ):
            runpy.run_path(manager.__file__, run_name='__main__')
            self.assertTrue((Path(temporary) / 'logs').is_dir())
        self.assertEqual([call.args for call in sleep.call_args_list], [(10,), (10,)])
        thread.return_value.start.assert_called_once()
        event.return_value.wait.assert_called_once()


@requires_postgres
class PoolDatabaseLifecycleTests(DatabaseFixture, unittest.TestCase):
    def test_only_unassigned_ready_and_expired_instances_are_claimed_for_teardown(self):
        template = self.sql(
            """INSERT INTO challenge_templates(name,category,difficulty,creator_id,is_active,ready_to_launch)
               VALUES (%s,'web','easy',%s,TRUE,TRUE) RETURNING id""", (self.username, self.user_id),
        )[0][0]
        ready = self.sql(
            """INSERT INTO challenges(challenge_template_id,subnet,lifecycle_state)
               SELECT %s,NULL,'READY' FROM generate_series(1,2) RETURNING id""", (template,),
        )
        reserved = self.sql(
            """INSERT INTO challenges(challenge_template_id,subnet,lifecycle_state,pre_assigned_user_id)
               VALUES (%s,NULL,'READY',%s) RETURNING id""", (template, self.user_id),
        )[0][0]
        expired = self.sql(
            """INSERT INTO challenges(challenge_template_id,subnet,lifecycle_state)
               VALUES (%s,NULL,'EXPIRED') RETURNING id""", (template,),
        )[0][0]
        database = self.psycopg2.connect(**self.settings)
        self.addCleanup(database.close)
        database.autocommit = True
        pool = manager.PoolManager(minimal_pool_size=1, maximal_pool_size=1)
        with patch.object(manager.threading, 'Thread') as thread:
            pool._check_and_maintain_pool(database)
            pool._teardown_expired_challenges(database)
        first, second = [call.kwargs for call in thread.call_args_list]
        self.assertEqual(first['target'], pool.managed_teardown)
        self.assertIn(first['args'][1], {item[0] for item in ready})
        self.assertEqual(second['args'], (expired,))
        self.assertEqual(second['target'], manager.teardown_challenge_backend)
        self.assertEqual(self.sql('SELECT lifecycle_state FROM challenges WHERE id=%s', (reserved,)), [('READY',)])
        self.assertEqual(thread.return_value.start.call_count, 2)

    def test_provisioning_counts_toward_target_and_reserved_warmups_do_not(self):
        template = self.sql(
            """INSERT INTO challenge_templates(name,category,difficulty,creator_id,is_active,ready_to_launch)
               VALUES (%s,'web','easy',%s,TRUE,TRUE) RETURNING id""", (self.username, self.user_id),
        )[0][0]
        self.sql("UPDATE challenge_templates SET is_active=FALSE WHERE id<>%s", (template,))
        self.sql("INSERT INTO challenges(challenge_template_id,subnet,lifecycle_state) VALUES (%s,NULL,'PROVISIONING')", (template,))
        self.sql("""INSERT INTO challenges(challenge_template_id,subnet,lifecycle_state,pre_assigned_user_id)
                    VALUES (%s,NULL,'PROVISIONING',%s)""", (template, self.user_id))
        database = self.psycopg2.connect(**self.settings)
        self.addCleanup(database.close)
        pool = manager.PoolManager(minimal_pool_size=2, maximal_pool_size=2)
        with patch.object(manager.threading, 'Thread') as thread:
            pool._check_and_maintain_pool(database)
        thread.assert_called_once_with(target=pool.managed_warmup, args=(template,), daemon=True)


    def test_pool_with_exact_ready_capacity_does_not_schedule_a_worker(self):
        template = self.sql(
            """INSERT INTO challenge_templates(name,category,difficulty,creator_id,is_active,ready_to_launch)
               VALUES (%s,'web','easy',%s,TRUE,TRUE) RETURNING id""", (self.username, self.user_id),
        )[0][0]
        self.sql("UPDATE challenge_templates SET is_active=FALSE WHERE id<>%s", (template,))
        self.sql(
            "INSERT INTO challenges(challenge_template_id,subnet,lifecycle_state) VALUES (%s,NULL,'READY')",
            (template,),
        )
        with self.psycopg2.connect(**self.settings) as database:
            self.addCleanup(database.close)
            pool = manager.PoolManager(minimal_pool_size=1, maximal_pool_size=1)
            with patch.object(manager.threading, 'Thread') as thread:
                pool._check_and_maintain_pool(database)
            thread.assert_not_called()
