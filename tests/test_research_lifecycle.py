"""Check retirement and scheduling contracts against private in-memory fixtures."""
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

from heist.monitoring import research_cleanup, research_schedule


class ResearchLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.database = MagicMock()
        self.cursor = self.database.cursor.return_value.__enter__.return_value
        self.archive = Mock()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_cleanup_deletes_only_the_claimed_attempt_and_requires_confirmation(self):
        for claim, confirmation in ((None, None), ((91, 7), (True,)), ((91, 7), (False,))):
            with self.subTest(claim=claim, confirmation=confirmation):
                self.cursor.reset_mock()
                self.archive.reset_mock()
                self.cursor.fetchone.side_effect = [claim, confirmation]
                if confirmation == (False,):
                    with self.assertRaisesRegex(RuntimeError, 'could not be acknowledged'):
                        research_cleanup.remove_one(self.database, self.archive)
                else:
                    self.assertIs(research_cleanup.remove_one(self.database, self.archive), claim is not None)
                statements = [call.args for call in self.cursor.execute.call_args_list]
                self.assertEqual(statements[0], ('SELECT api.research_queue_expired_deletion()',))
                self.assertEqual(statements[1], ('SELECT attempt_id, actor_id FROM api.research_claim_deletion()',))
                if claim:
                    self.archive.delete.assert_called_once_with(91, actor_id=7)
                    self.assertEqual(statements[-1], ('SELECT api.research_complete_deletion(%s)', (91,)))
                else:
                    self.archive.delete.assert_not_called()
                    self.assertEqual(len(statements), 2)

    def test_cleanup_checks_receipt_presence_and_reports_the_job_result(self):
        self.cursor.fetchone.side_effect = [(True,), None]

        def reconcile(exists):
            self.assertTrue(exists(91, 'kept'))
            self.assertFalse(exists(91, 'absent'))
            return True

        self.archive.reconcile_receipt.side_effect = reconcile
        self.assertTrue(research_cleanup.reconcile_one(self.database, self.archive))
        self.cursor.execute.assert_called_with('SELECT api.research_chunk_exists(%s,%s)', (91, 'absent'))
        argv = ['--environment', 'worker.env', '--directory', str(self.root)]
        with (
            patch.object(research_cleanup, 'configuration', return_value={}),
            patch.object(research_cleanup, 'connect', return_value=self.database),
            patch.object(research_cleanup, 'ResearchArchive', return_value=self.archive),
            patch.object(research_cleanup, 'reconcile_one', side_effect=[True, False]),
            patch.object(research_cleanup, 'remove_one', side_effect=[True, False]),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(research_cleanup.main(argv), 0)
            self.assertEqual(research_cleanup.main(argv), 0)
        self.assertEqual(output.getvalue().splitlines(), [
            'Research chunk receipt reconciled', 'Research recording removed', 'No pending research deletion',
        ])
        self.assertEqual(self.database.close.call_count, 2)

    def test_scheduler_waits_between_samples_and_removes_inactive_sources(self):
        now = Mock()
        now.monotonic.side_effect = [0, 7, 16, 20, 20]
        jobs = [Mock(**{'poll.return_value': 0}) for _ in range(2)]
        start = Mock(side_effect=jobs)
        ending = Mock(side_effect=[False, False, False, True])
        discover = Mock(side_effect=[[9], [9], [10]])
        with patch.object(research_schedule, 'time', now):
            research_schedule.schedule(discover, start, ending, workers=1)
        self.assertEqual([call.args for call in start.call_args_list], [(9,), (10,)])
        jobs[0].terminate.assert_not_called()
        jobs[1].terminate.assert_not_called()
        jobs[1].wait.assert_called_once_with(timeout=5)

    def test_scheduler_escalates_to_kill_only_if_worker_does_not_stop(self):
        worker = Mock(**{'poll.return_value': None})
        worker.wait.side_effect = [subprocess.TimeoutExpired('fixture', 5), 0]
        ending = Mock(side_effect=[False, True])
        with patch.object(research_schedule.time, 'sleep'):
            research_schedule.schedule(lambda: [9], lambda _: worker, ending, workers=1)
        worker.terminate.assert_called_once()
        worker.kill.assert_called_once()
        self.assertEqual(worker.wait.call_count, 2)

    def test_scheduler_cli_uses_only_bound_sources_and_closes_its_connection(self):
        self.cursor.fetchall.return_value = [(91,), (92,)]
        argv = ['--environment', 'worker.env', '--spool', str(self.root),
                '--ssh-config', 'storage.ssh', '--workers', '2']
        signals = Mock()

        def run(discover, start, stopping, *, workers):
            self.assertEqual(workers, 2)
            self.assertEqual(discover(), [91, 92])
            self.assertFalse(stopping())
            start(91)
            handler = signals.signal.call_args_list[0].args[1]
            handler(None, None)
            self.assertTrue(stopping())

        with (
            patch.object(research_schedule, 'signal', signals),
            patch.object(research_schedule, 'configuration', side_effect=[
                {'HEIST_TRAINING_CAPTURE_ENABLED': '1'}, {},
            ]),
            patch.object(research_schedule, 'connect', return_value=self.database),
            patch.object(research_schedule, 'schedule', side_effect=run),
            patch.object(research_schedule.subprocess, 'Popen') as spawn,
            redirect_stderr(io.StringIO()) as stderr,
        ):
            self.assertEqual(research_schedule.main(argv), 0)
            self.assertEqual(research_schedule.main(argv), 1)
        self.assertEqual(stderr.getvalue(), 'Research packet scheduling unavailable\n')
        self.database.close.assert_called_once()
        self.assertIn('heist.monitoring.research_collect', spawn.call_args.args[0])
        self.assertEqual(spawn.call_args.args[0][5:7], ['--source', '91'])

    def test_cli_entrypoints_require_explicit_fixture_configuration(self):
        for module, missing in (('research_cleanup', '--directory'), ('research_schedule', '--spool')):
            with self.subTest(module=module):
                result = subprocess.run(
                    [sys.executable, '-m', 'heist.monitoring.' + module], capture_output=True, timeout=10,
                )
                self.assertEqual((result.returncode, result.stdout), (2, b''))
                self.assertIn(missing.encode(), result.stderr)
