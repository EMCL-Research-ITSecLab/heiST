from datetime import datetime, timedelta, timezone
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import time
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
import unittest
from unittest.mock import MagicMock, Mock, patch

from heist.monitoring import research_receiver
from heist.monitoring.research_archive import ArchiveFull, ResearchArchive
from heist.monitoring.research_receiver import read_manifest, receive, verify_payload
from heist.monitoring.research_sender import send


def host_recording(start, **scope):
    content = json.dumps({
        'at': start.isoformat(), 'kind': 'command', 'summary': 'Synthetic command', 'command': 'true',
    }).encode() + b'\n'
    manifest = {
        'schema': 1, 'purpose': 'training', 'scope': 'isolated-instance',
        'participants_complete': True, 'closed': True,
        'participants': [{'user_id': 7, 'preference_revision': 1}],
        'started_at': start.isoformat(),
        'ended_at': (start + timedelta(microseconds=1)).isoformat(),
        'attempt_id': 19, 'instance_id': 11, 'source_id': 123, 'kind': 'host-events',
        'sha256': hashlib.sha256(content).hexdigest(), 'bytes': len(content),
        'records': 1, 'dropped': 0, **scope,
    }
    return manifest, content


def frame(manifest, payload):
    compressed = subprocess.check_output(['zstd', '-q', '-19', '-c'], input=payload)
    return io.BytesIO(json.dumps(manifest).encode() + b'\n' + compressed)


class ResearchReceiverTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.archive = ResearchArchive(self.directory / 'research', reserve=0)
        self.start = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
        self.manifest, self.payload = host_recording(self.start)

    def store(self, stream, manifest=None, **options):
        manifest = self.manifest if manifest is None else manifest
        return self.archive.receive(
            manifest, stream, wire_zstd=True, enabled=True,
            preferences=lambda: {7: {'opted_out': False, 'revision': 1, 'updated_at': self.start}},
            verify_payload=lambda path, kind: verify_payload(path, kind, manifest),
            clock=lambda: self.start + timedelta(seconds=1), **options,
        )

    def test_sender_round_trip_preserves_zstd_and_drains_retries(self):
        source = self.directory / 'events.jsonl'
        source.write_bytes(self.payload)
        metadata = self.directory / 'manifest.json'
        metadata.write_text(json.dumps(self.manifest, indent=2))
        with TemporaryFile() as output:
            send(metadata, source, output)
            output.seek(0)
            manifest = read_manifest(output)
            encoded = output.read()
        receipt = self.store(io.BytesIO(encoded), manifest)
        retry = io.BytesIO(encoded)
        self.assertEqual(self.store(retry, manifest), receipt)
        self.assertEqual(retry.read(), b'')
        stored = self.directory / 'research' / 'attempts' / '19' / receipt / 'payload.jsonl.zst'
        self.assertEqual(stored.read_bytes(), encoded)

    def test_bad_zstd_and_timestamp_leave_no_recording(self):
        wire = frame(self.manifest, self.payload)
        read_manifest(wire)
        compressed = wire.read()
        invalid = (
            (self.payload, self.manifest),
            (compressed[:-1], self.manifest),
            (compressed, {**self.manifest, 'bytes': len(self.payload) - 1}),
            (compressed, {**self.manifest, 'started_at': self.manifest['ended_at'],
                          'ended_at': (self.start + timedelta(microseconds=2)).isoformat()}),
        )
        for data, manifest in invalid:
            with self.subTest(data=data[:4], start=manifest['started_at']), self.assertRaises(ValueError):
                self.store(io.BytesIO(data), manifest)
        self.assertFalse(list(self.archive.attempts.rglob('payload.*')))

    def test_receipt_rejection_and_uncertain_commit_reconciliation(self):
        wire = frame(self.manifest, self.payload)
        read_manifest(wire)
        compressed = wire.read()
        with self.assertRaises(PermissionError):
            self.store(io.BytesIO(compressed), commit_receipt=lambda _: False)
        self.assertFalse(list(self.archive.attempts.rglob('payload.*')))

        def unavailable(_):
            raise ConnectionError('Fixture interrupted the receipt transaction')

        for committed in (False, True):
            with self.subTest(committed=committed), self.assertRaises(ConnectionError):
                self.store(io.BytesIO(compressed), commit_receipt=unavailable)
            self.assertFalse(self.archive.reconcile_receipt(lambda *_: False))
            self.assertTrue(self.archive.reconcile_receipt(lambda *_: committed,
                                                           clock=lambda: time.time() + 301))
            self.assertEqual(bool(list(self.archive.attempts.rglob('payload.*'))), committed)
            self.assertFalse(list(self.archive.attempts.rglob('.receipt-pending')))

    def test_disabled_receiver_and_duplicate_header_keys(self):
        unopened = io.BytesIO(b'invalid')
        with self.assertRaisesRegex(PermissionError, 'training_disabled'):
            receive(None, self.archive, unopened)
        self.assertEqual(unopened.tell(), 0)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            read_manifest(io.BytesIO(b'{"bytes":1,"bytes":2}\n'))

    @unittest.skipUnless(shutil.which('capinfos'), 'capinfos is required for packet validation')
    def test_packet_count_and_interval(self):
        # One synthetic Ethernet frame in a microsecond-precision PCAPNG.
        timestamp = int(self.start.timestamp()) * 1_000_000
        section = struct.pack('<IIIHHqI', 0x0A0D0D0A, 28, 0x1A2B3C4D, 1, 0, -1, 28)
        interface = struct.pack('<IIHHII', 1, 20, 1, 0, 65535, 20)
        frame_data = b'\xff' * 6 + b'\x00' * 6 + b'\x08\x06' + b'\x00' * 46
        packet = struct.pack('<7I', 6, 92, 0, timestamp >> 32, timestamp & 0xFFFFFFFF, 60, 60)
        source = self.directory / 'capture.pcapng'
        source.write_bytes(section + interface + packet + frame_data + struct.pack('<I', 92))
        verify_payload(source, 'packets', self.manifest)
        with self.assertRaisesRegex(ValueError, 'count'):
            verify_payload(source, 'packets', {**self.manifest, 'records': 2})


    def test_manifest_validation_rejects_bad_framing_metadata_and_intervals(self):
        for raw in (b'{}', b'[]\n', b'{}\n', b' ' * research_receiver.HEADER_LIMIT + b'\n'):
            with self.subTest(raw=raw[:12]), self.assertRaises(ValueError):
                read_manifest(io.BytesIO(raw))
        for changes in (
            {'participants': 'invalid'}, {'participants': []}, {'participants': [None]},
            {'participants': [{'user_id': 7}]}, {'dropped': -1}, {'dropped': True},
            {'ended_at': self.start.isoformat()},
            {'ended_at': (self.start + timedelta(minutes=11)).isoformat()},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                header = json.dumps(self.manifest | changes).encode() + b'\n'
                read_manifest(io.BytesIO(header))
        for loss in (None, 0, 7):
            header = json.dumps(self.manifest | {'dropped': loss}).encode() + b'\n'
            self.assertEqual(read_manifest(io.BytesIO(header))['dropped'], loss)

    def test_host_records_require_known_types_text_and_timestamp_within_interval(self):
        path = self.directory / 'events.jsonl'
        event = json.loads(self.payload)
        for changes in (
            {'kind': 'unexpected'}, {'summary': 1}, {'command': {}}, {'guest_id': 5},
            {'at': (self.start - timedelta(microseconds=1)).isoformat()},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                path.write_bytes(json.dumps(event | changes).encode() + b'\n')
                verify_payload(path, 'host-events', self.manifest)
        for raw in (b'x' * (research_receiver.EVENT_LIMIT + 1), self.payload.rstrip(b'\n')):
            with self.subTest(size=len(raw)), self.assertRaisesRegex(ValueError, 'record size or framing'):
                path.write_bytes(raw)
                verify_payload(path, 'host-events', self.manifest)

    def test_packet_metadata_rejects_wrong_formats_and_out_of_window_samples(self):
        path = self.directory / 'capture.pcapng'
        with patch.object(research_receiver.subprocess, 'run') as command:
            for reply in ('missing columns', 'file\tpcap\t1\t1.0\t1.0'):
                command.return_value.stdout = reply
                with self.assertRaisesRegex(ValueError, 'closed PCAPNG'):
                    research_receiver.packet_metadata(path)
            command.return_value.stdout = 'file\tpcapng\t0\tx\tx'
            self.assertEqual(research_receiver.packet_metadata(path), (0, None, None))
            command.return_value.stdout = 'file\tpcapng\t1\t1.0\t1.0'
            with self.assertRaisesRegex(ValueError, 'outside the chunk interval'):
                verify_payload(path, 'packets', self.manifest)
        valid_but_unknown = json.dumps(self.manifest | {'kind': 'unknown'}).encode() + b'\n'
        with self.assertRaisesRegex(ValueError, 'Unknown recording stream'):
            receive(None, self.archive, io.BytesIO(valid_but_unknown), enabled=True)

    def test_cli_classifies_storage_failures_without_emitting_private_details(self):
        receipt = {'attempt_id': '19', 'chunk_id': 'fixture'}
        argv = ['--environment', 'fixture.env', '--directory', str(self.directory / 'research')]
        cases = ((None, None), (ArchiveFull('private capacity message'), 'capacity'),
                 (PermissionError('private policy message'), 'policy'),
                 (OSError('private system message'), 'recording_rejected'))
        for error, expected in cases:
            with (
                self.subTest(expected=expected),
                redirect_stderr(io.StringIO()) as stderr,
                redirect_stdout(io.StringIO()) as stdout,
                patch.object(sys, 'stdin', Mock(buffer=io.BytesIO())),
                patch.object(research_receiver, 'configuration', return_value={'HEIST_TRAINING_CAPTURE_ENABLED': '1'}),
                patch.object(research_receiver, 'connect') as connect,
                patch.object(research_receiver, 'receive', return_value=receipt, side_effect=error),
                patch.object(research_receiver, 'signal') as signal,
            ):
                self.assertEqual(research_receiver.main(argv), int(error is not None))
                connect.return_value.close.assert_called_once()
                self.assertEqual(signal.alarm.call_args.args, (0,))
                if error is None:
                    self.assertEqual(json.loads(stdout.getvalue()), receipt)
                    self.assertEqual(stderr.getvalue(), '')
                else:
                    self.assertEqual(json.loads(stderr.getvalue()), {'error': expected})
                    self.assertEqual(stdout.getvalue(), '')
        with self.assertRaisesRegex(TimeoutError, 'transfer timed out'):
            research_receiver._timed_out(None, None)

    def test_receiver_entrypoint_denies_disabled_capture_without_opening_storage(self):
        environment = self.directory / 'fixture.env'
        environment.write_text('HEIST_TRAINING_CAPTURE_ENABLED=0\n')
        environment.chmod(0o600)
        storage = self.directory / 'unopened'
        result = subprocess.run(
            [sys.executable, '-m', 'heist.monitoring.research_receiver', '--environment', str(environment),
             '--directory', str(storage)],
            input=b'fixture input', capture_output=True, timeout=10,
        )
        self.assertEqual((result.returncode, result.stdout), (1, b''))
        self.assertEqual(json.loads(result.stderr), {'error': 'policy'})
        self.assertFalse(storage.exists())


    def test_receive_binds_packet_validation_and_commit_to_the_same_source(self):
        manifest = self.manifest | {'kind': 'packets'}
        stream = io.BytesIO(json.dumps(manifest).encode() + b'\nfixture bytes')
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.side_effect = [None, (7, False, 1, self.start), (True,)]
        scope = {'hosts': ('192.0.2.1', '192.0.2.2')}
        parameters = (manifest['attempt_id'], manifest['instance_id'], 'packets', manifest['source_id'],
                      manifest['started_at'], manifest['ended_at'])
        path = self.directory / 'capture.pcapng'

        def store(metadata, data, **options):
            self.assertEqual(metadata, manifest)
            self.assertEqual(data.read(), b'fixture bytes')
            self.assertTrue(options['reverify_existing'])
            self.assertEqual(options['preferences'](), {})
            self.assertEqual(options['preferences'](), {
                7: {'opted_out': False, 'revision': 1, 'updated_at': self.start},
            })
            options['verify_payload'](path, 'packets')
            self.assertTrue(options['commit_receipt']('fixture-chunk'))
            return 'fixture-chunk'

        archive = Mock()
        archive.receive.side_effect = store
        with (
            patch.object(research_receiver, 'verify_payload') as verify,
            patch.object(research_receiver, 'packet_scope', return_value=scope) as lookup,
            patch.object(research_receiver, 'verify_internal_packets') as verify_scope,
        ):
            receipt = receive(connection, archive, stream, enabled=True)
        self.assertEqual(receipt, {'attempt_id': str(manifest['attempt_id']), 'chunk_id': 'fixture-chunk'})
        verify.assert_called_once_with(path, 'packets', manifest)
        lookup.assert_called_once_with(connection, *parameters[:2], parameters[3])
        verify_scope.assert_called_once_with(path, scope)
        self.assertIn('research_commit_internal_packet', cursor.execute.call_args.args[0])
        self.assertEqual(cursor.execute.call_args.args[1][:len(parameters)], parameters)
