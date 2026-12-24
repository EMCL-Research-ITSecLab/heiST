from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import time
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
import unittest

from heist.monitoring.research_archive import ResearchArchive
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
