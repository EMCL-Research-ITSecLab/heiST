from contextlib import nullcontext, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import MagicMock, Mock, patch

from heist.monitoring import research_collect
from heist.monitoring.research_collect import host_events, tap_bindings
from heist.monitoring.research_schedule import schedule


class ResearchCollectionTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bridge = self.root / 'vrt0000001'
        (self.bridge / 'brif').mkdir(parents=True)
        (self.bridge / 'ifindex').write_text('2')

    def port(self, name, index):
        port = self.root / name
        port.mkdir()
        (port / 'tun_flags').write_text('0x1002')
        (port / 'ifindex').write_text(str(index))
        (port / 'master').symlink_to(self.bridge)
        (self.bridge / 'brif' / name).symlink_to(port)

    def test_isolated_bridge_requires_all_and_only_assigned_guest_taps(self):
        self.port('tap321i1', 17)
        self.port('tap322i0', 18)
        self.assertEqual(tap_bindings(self.bridge.name, [322, 321], interfaces=self.root),
                         (2, (('tap321i1', 17), ('tap322i0', 18))))
        with self.assertRaises(PermissionError):
            tap_bindings(self.bridge.name, [321], interfaces=self.root)
        self.port('eth0', 5)
        with self.assertRaises(PermissionError):
            tap_bindings(self.bridge.name, [321, 322], interfaces=self.root)

    def test_host_input_checks_policy_and_preserves_complete_records(self):
        reader, writer = os.pipe()
        with os.fdopen(writer, 'wb') as source:
            source.write(b'{"kind":"process"}\n{"kind":"command"}\n')
        checks = []
        output = self.root / 'events.jsonl'
        with os.fdopen(reader, 'rb') as feed:
            self.assertEqual(host_events(output, lambda: checks.append(True), feed, time.monotonic()+2), 2)
        self.assertGreaterEqual(len(checks), 2)
        self.assertEqual(output.read_bytes(), b'{"kind":"process"}\n{"kind":"command"}\n')

    def test_scheduler_caps_concurrency_and_stops_every_worker_on_policy_failure(self):
        discover = Mock(side_effect=[[4, 6, 8], [4, 6, 8], ConnectionError('Policy unavailable')])
        jobs = {source: Mock(**{'poll.return_value': None}) for source in (4, 6, 8)}
        start = Mock(side_effect=jobs.get)
        with patch('heist.monitoring.research_schedule.time.sleep'), self.assertRaises(ConnectionError):
            schedule(discover, start, lambda: False, workers=2)
        self.assertEqual([call.args[0] for call in start.call_args_list], [4, 6])
        jobs[4].terminate.assert_called_once()
        jobs[6].terminate.assert_called_once()
        jobs[8].terminate.assert_not_called()

    def test_isolated_bridge_requires_every_tap_to_belong_to_the_bridge(self):
        with self.assertRaisesRegex(ValueError, 'isolated heiST bridge'):
            tap_bindings('unexpected', [321], interfaces=self.root)
        for assigned in ([], [321]):
            with self.subTest(assigned=assigned), self.assertRaisesRegex(PermissionError, 'incomplete'):
                tap_bindings(self.bridge.name, assigned, interfaces=self.root)
        self.port('tap321i0', 11)
        (self.root / 'tap321i0' / 'tun_flags').unlink()
        with self.assertRaisesRegex(PermissionError, 'local guest TAP'):
            tap_bindings(self.bridge.name, [321], interfaces=self.root)

    def test_host_input_does_not_publish_truncated_or_oversized_records(self):
        for index, (data, error, limits) in enumerate((
            (b'partial', 'Truncated host event', {}),
            (b'x' * 8, 'Oversized host event', {'EVENT_LIMIT': 8}),
            (b'abc\ndef\n', 'chunk is too large', {'MAX_CHUNK': 6}),
        )):
            override = patch.multiple(research_collect, **limits) if limits else nullcontext()
            with self.subTest(data=data), override:
                reader, writer = os.pipe()
                with os.fdopen(writer, 'wb') as source:
                    source.write(data)
                with os.fdopen(reader, 'rb') as feed:
                    with self.assertRaisesRegex(ValueError, error):
                        host_events(self.root / f'bad-{index}.jsonl', Mock(), feed, time.monotonic() + 2)

    def test_host_capture_rechecks_policy_after_a_wait_without_data(self):
        feed = Mock()
        readiness = [((), (), ()), ([feed], (), ()), ([feed], (), ())]
        with (
            patch.object(research_collect.select, 'select', side_effect=readiness),
            patch.object(research_collect, 'os', Mock(read=Mock(side_effect=[b'event\n', b'']))),
        ):
            policy = Mock()
            self.assertEqual(host_events(self.root / 'events.jsonl', policy, feed, time.monotonic() + 2), 1)
        self.assertEqual(policy.call_count, 3)

    def test_packet_capture_keeps_the_same_topology_and_reaps_failed_processes(self):
        path = self.root / 'fixture.pcapng'
        topology = (2, (('tap321i0', 11),))
        for status, changed, expected in ((0, False, None), (1, False, ValueError), (0, True, PermissionError)):
            with self.subTest(status=status, topology_changed=changed):
                process = MagicMock()
                process.__enter__.return_value = process
                process.wait.side_effect = [subprocess.TimeoutExpired('fixture', 2), status]
                bindings = [topology, topology, (3, topology[1]) if changed else topology]
                with (
                    patch.object(research_collect, 'tap_bindings', side_effect=bindings),
                    patch.object(research_collect, 'capture_filter', return_value='fixture filter'),
                    patch.object(research_collect.subprocess, 'Popen', return_value=process) as spawn,
                    patch.object(research_collect, 'packet_metadata', return_value=(2, None, None)) as metadata,
                ):
                    policy = Mock()
                    arguments = (path, policy, 'vrt0000001', [321], {})
                    if expected:
                        with self.assertRaises(expected):
                            research_collect.packets(*arguments)
                        metadata.assert_not_called()
                        process.kill.assert_called_once()
                    else:
                        self.assertEqual(research_collect.packets(*arguments), 2)
                        metadata.assert_called_once_with(path)
                        process.kill.assert_not_called()
                    self.assertEqual(policy.call_count, 3)
                    self.assertEqual(spawn.call_args.args[0][-2:], ['-i', 'tap321i0'])

    def test_delivery_matches_the_remote_receipt_to_the_exact_manifest(self):
        ssh = self.root / 'storage.ssh'
        ssh.touch()
        manifest = self.root / 'manifest.json'
        manifest.write_text('{"attempt_id":91}')
        payload = self.root / 'fixture.jsonl'
        payload.write_bytes(b'fixture')
        expected = {'attempt_id': '91', 'chunk_id': sha256(b'{"attempt_id":91}').hexdigest()}
        with self.assertRaisesRegex(ValueError, 'SSH destination'):
            research_collect.deliver(Path('relative'), manifest, payload)
        with self.assertRaisesRegex(ValueError, 'SSH destination'):
            research_collect.deliver(self.root / 'missing.ssh', manifest, payload)
        for response, code, error in (
            (json.dumps(expected).encode(), 0, None),
            (b'x' * 1025, 0, 'Storage rejected'),
            (b'{}', 1, 'Storage rejected'),
            (b'{"attempt_id":"other"}', 0, 'Invalid storage receipt'),
            (b'{"attempt_id":"91"}', 0, 'Invalid storage receipt'),
        ):
            with self.subTest(response=response[:30], code=code):
                process = MagicMock()
                process.__enter__.return_value = process
                process.stdin = io.BytesIO()
                process.stdout = io.BytesIO(response)
                process.wait.return_value = code
                with (
                    patch.object(research_collect.subprocess, 'Popen', return_value=process) as spawn,
                    patch.object(research_collect, 'send') as send,
                ):
                    if error:
                        with self.assertRaisesRegex(ValueError, error):
                            research_collect.deliver(ssh, manifest, payload)
                        process.kill.assert_called_once()
                    else:
                        self.assertEqual(research_collect.deliver(ssh, manifest, payload), expected)
                        process.kill.assert_not_called()
                    send.assert_called_once_with(manifest, payload, process.stdin)
                    self.assertIn('StrictHostKeyChecking=yes', spawn.call_args.args[0])

    def test_collect_handles_empty_capture_and_refuses_a_reassigned_source(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        identity = (91, 101, 2, 1, 'vrt0000001', [321])
        cursor.fetchall.return_value = []
        with self.assertRaisesRegex(PermissionError, 'single eligible attempt'):
            research_collect.source_binding(connection, 'host-events', 321)

        spool = self.root / 'spool'
        ssh = self.root / 'storage.ssh'
        cursor.fetchall.return_value = [identity]
        with patch.object(research_collect, 'host_events', return_value=0):
            self.assertIsNone(research_collect.collect(connection, spool, ssh, 'host-events', 321, None))
        self.assertEqual(list(spool.iterdir()), [])

        cursor.fetchall.side_effect = [[identity], [(92, *identity[1:])]]
        with patch.object(research_collect, 'host_events', return_value=1):
            with self.assertRaisesRegex(PermissionError, 'assignment changed'):
                research_collect.collect(connection, spool, ssh, 'host-events', 321, None)
        self.assertEqual(list(spool.iterdir()), [])

    def test_publish_checks_the_payload_and_records_its_source_identity(self):
        path = self.root / 'fixture.jsonl'
        start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        path.write_text(json.dumps({'at': start.isoformat(), 'kind': 'process', 'summary': 'fixture'}) + '\n')
        identity = (91, 101, 7, 3)
        ssh = self.root / 'storage.ssh'
        with patch.object(research_collect, 'deliver', return_value={'chunk_id': 'fixture'}) as deliver:
            receipt = research_collect.publish_chunk(self.root, path, ssh, 'host-events', 321, identity,
                                                      start, start + timedelta(seconds=1), 1)
        self.assertEqual(receipt, {'chunk_id': 'fixture'})
        manifest = self.root / 'manifest.json'
        deliver.assert_called_once_with(ssh, manifest, path)
        contents = json.loads(manifest.read_text())
        self.assertEqual(contents['participants'], [{'user_id': 7, 'preference_revision': 3}])
        self.assertEqual((contents['attempt_id'], contents['instance_id'], contents['source_id']), (91, 101, 321))
        self.assertEqual(contents['sha256'], sha256(path.read_bytes()).hexdigest())

    def test_packet_collection_binds_scope_before_collecting_and_publishing(self):
        connection = MagicMock()
        identity = (91, 101, 2, 1, 'vrt0000001', [321])
        connection.cursor.return_value.__enter__.return_value.fetchall.return_value = [identity]
        ssh = self.root / 'storage.ssh'
        scope = {'hosts': ('192.0.2.1', '192.0.2.2')}
        with (
            patch.object(research_collect, 'packet_scope', return_value=scope) as lookup,
            patch.object(research_collect, 'packets', return_value=2) as packets,
            patch.object(research_collect, 'publish_chunk', return_value={'chunk_id': 'fixture'}) as publish,
        ):
            receipt = research_collect.collect(connection, self.root / 'spool', ssh, 'packets', 9, None)
        self.assertEqual(receipt, {'chunk_id': 'fixture'})
        lookup.assert_called_once_with(connection, 91, 101, 9)
        self.assertEqual(packets.call_args.args[2:], (*identity[4:], scope))
        self.assertEqual(publish.call_args.args[2:6], (ssh, 'packets', 9, identity))

    def test_cli_prints_a_receipt_only_if_a_sample_was_published(self):
        environment = self.root / 'fixture.env'
        environment.write_text('HEIST_TRAINING_CAPTURE_ENABLED=0\n')
        environment.chmod(0o600)
        argv = ['--environment', str(environment), '--spool', str(self.root / 'spool'),
                '--ssh-config', str(self.root / 'storage.ssh'), '--kind', 'packets', '--source', '9']
        result = subprocess.run([sys.executable, '-m', 'heist.monitoring.research_collect', *argv],
                                input=b'fixture', capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, b'', b'Research collection unavailable\n'))
        for receipt in ({'chunk_id': 'fixture'}, None):
            with (
                self.subTest(receipt=receipt),
                patch.object(research_collect, 'configuration', return_value={'HEIST_TRAINING_CAPTURE_ENABLED': '1'}),
                patch.object(research_collect, 'connect') as connect,
                patch.object(research_collect, 'signal') as signal,
                patch.object(research_collect, 'collect', return_value=receipt) as collect,
                patch.object(sys, 'stdin', Mock(buffer=io.BytesIO())),
                redirect_stdout(io.StringIO()) as stdout,
                redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(research_collect.main(argv), 0)
                self.assertEqual(signal.alarm.call_args.args, (0,))
                self.assertEqual(collect.call_args.args[3:5], ('packets', 9))
                connect.return_value.close.assert_called_once()
                self.assertEqual(stdout.getvalue(), json.dumps(receipt) + '\n' if receipt else '')
        with self.assertRaisesRegex(InterruptedError, 'Collection interrupted'):
            research_collect._interrupted(None, None)


    def test_expired_collection_window_does_not_read_the_host_feed(self):
        path = self.root / 'empty.jsonl'
        policy = Mock()
        with patch.object(research_collect.select, 'select') as readiness:
            self.assertEqual(host_events(path, policy, Mock(), time.monotonic() - 1), 0)
        policy.assert_not_called()
        readiness.assert_not_called()
        self.assertEqual(path.read_bytes(), b'')
