from datetime import datetime, timedelta, timezone
import hashlib
import io
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from heist.monitoring.research_archive import ArchiveFull, ResearchArchive


NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
PAYLOAD = b'{"event":"synthetic"}\n'


class ResearchArchiveTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'research'
        self.archive = ResearchArchive(self.path, reserve=0)
        self.manifest = {
            'schema': 1, 'purpose': 'training', 'scope': 'isolated-instance',
            'participants_complete': True, 'closed': True,
            'participants': [{'user_id': 7, 'preference_revision': 1}],
            'started_at': (NOW - timedelta(minutes=2)).isoformat(),
            'ended_at': (NOW - timedelta(minutes=1)).isoformat(),
            'attempt_id': 19, 'instance_id': 11, 'source_id': 123, 'kind': 'host-events',
            'sha256': hashlib.sha256(PAYLOAD).hexdigest(), 'bytes': len(PAYLOAD),
        }
        self.preference = {'opted_out': False, 'revision': 1, 'updated_at': NOW - timedelta(days=1)}

    def receive(self, payload=PAYLOAD, *, verify=None, enabled=True):
        def verify_fixture(path, kind):
            self.assertEqual(kind, 'host-events')
            self.assertEqual(path.read_bytes(), PAYLOAD)
        return self.archive.receive(
            self.manifest, io.BytesIO(payload),
            preferences=lambda: {7: self.preference},
            verify_payload=verify or verify_fixture, enabled=enabled, clock=lambda: NOW)

    def test_receipt_is_idempotent_and_round_trips_zstd(self):
        first = self.receive()
        self.assertEqual(self.receive(), first)
        self.assertEqual(list((self.path / 'attempts' / '19').iterdir()),
                         [self.path / 'attempts' / '19' / first])
        artifact = self.path / 'attempts' / '19' / first / 'payload.jsonl.zst'
        self.assertEqual(subprocess.check_output(['zstd', '-qdc', '--', str(artifact)]), PAYLOAD)

    def test_delete_is_idempotent_and_blocks_replay(self):
        self.receive()
        self.archive.delete(19, actor_id=3, now=NOW)
        self.archive.delete(19, actor_id=3, now=NOW)
        self.assertFalse((self.path / 'attempts' / '19').exists())
        self.assertTrue((self.path / 'audit' / 'deleted-19.json').is_file())
        with self.assertRaisesRegex(ValueError, 'already been deleted'):
            self.receive()

    def test_revocation_during_verification_discards_pending_payload(self):
        def opt_out(path, kind):
            self.preference['opted_out'] = True
        with self.assertRaisesRegex(PermissionError, 'opted_out'):
            self.receive(verify=opt_out)
        self.assertFalse(list((self.path / 'attempts').rglob('payload.*')))
        self.assertFalse(list((self.path / 'attempts').glob('.pending-*')))

    def test_incomplete_corrupt_and_disabled_transfers_cannot_publish(self):
        for payload in (PAYLOAD[:-1], PAYLOAD + b'!', b'x' * len(PAYLOAD)):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.receive(payload)
        with self.assertRaisesRegex(PermissionError, 'training_disabled'):
            self.receive(enabled=False)
        self.assertFalse(list((self.path / 'attempts').rglob('payload.*')))

    def test_capacity_limit_preserves_space_and_existing_content(self):
        self.receive()
        stored_bytes = sum(file.stat().st_size for file in (self.path / 'attempts').glob('*/*/*'))
        self.archive = ResearchArchive(self.path, quota=stored_bytes, reserve=0)
        self.manifest['source_id'] += 1
        with self.assertRaises(ArchiveFull):
            self.receive()
        self.assertEqual(len(list((self.path / 'attempts').rglob('payload.*'))), 1)
