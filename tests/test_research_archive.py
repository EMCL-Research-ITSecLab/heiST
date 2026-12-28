from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import time
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from heist.monitoring import research_archive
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

    def receive(self, payload=PAYLOAD, *, verify=None, enabled=True, **options):
        def verify_fixture(path, kind):
            self.assertEqual(kind, 'host-events')
            self.assertEqual(path.read_bytes(), PAYLOAD)
        return self.archive.receive(
            self.manifest, io.BytesIO(payload),
            preferences=lambda: {7: self.preference},
            verify_payload=verify or verify_fixture, enabled=enabled, clock=lambda: NOW, **options)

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

    def test_manifest_validation_uses_typed_bounded_fields_and_ordered_timestamps(self):
        for changes, reason in (
            ({'kind': 'unexpected'}, 'Unknown recording stream'),
            ({'bytes': 0}, 'Invalid recording chunk size'),
            ({'started_at': None}, 'Missing recording timestamp'),
            ({'started_at': NOW.replace(tzinfo=None).isoformat()}, 'require a timezone'),
            ({'started_at': self.manifest['ended_at']}, 'Invalid recording interval'),
            ({'sha256': 'unknown'}, 'Invalid recording checksum'),
            ({'padding': 'x' * 65536}, 'manifest exceeds size limit'),
        ):
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    self.archive.receive(
                        self.manifest | changes, io.BytesIO(PAYLOAD),
                        preferences=lambda: {7: self.preference}, verify_payload=Mock(), enabled=True,
                        clock=lambda: NOW,
                    )

    def test_storage_limits_include_reserve_wire_expansion_and_staged_receipts(self):
        for quota, reserve in ((256 * research_archive.GIB, -1), (0, 0), (False, 0), (1, True)):
            with self.subTest(quota=quota, reserve=reserve), self.assertRaises(ValueError):
                ResearchArchive(self.path, reserve=reserve, quota=quota)
        with self.assertRaisesRegex(ValueError, 'dedicated research directory'):
            ResearchArchive(self.path.parent)
        with patch.object(research_archive.shutil, 'disk_usage', return_value=Mock(free=0)):
            with self.assertRaisesRegex(ArchiveFull, 'backup reserve'):
                self.receive()
        with patch.object(research_archive, 'MAX_ENCODED_CHUNK', 8):
            with self.assertRaisesRegex(ValueError, 'Compressed recording exceeds'):
                self.receive(b'x' * 9, wire_zstd=True)
        self.archive = ResearchArchive(self.path, quota=1, reserve=0)
        with self.assertRaisesRegex(ArchiveFull, 'Research storage quota reached'):
            self.receive()
        self.assertEqual(list(self.archive.attempts.rglob('payload.*')), [])

    def test_inconsistent_stream_and_invalid_compression_are_rejected(self):
        source = Mock()
        source.read.return_value = PAYLOAD + b'extra'
        with self.assertRaisesRegex(ValueError, 'exceeds declared size'):
            self.archive.receive(
                self.manifest, source, preferences=lambda: {7: self.preference}, verify_payload=Mock(),
                enabled=True, clock=lambda: NOW,
            )
        encoded = subprocess.check_output(['zstd', '-qc'], input=PAYLOAD)
        with self.assertRaisesRegex(ValueError, 'Invalid zstd recording'):
            self.receive(encoded + b'garbage', wire_zstd=True)
        self.assertEqual(list(self.archive.attempts.rglob('payload.*')), [])

    def test_replay_revalidates_stored_content_and_rejects_revoked_commit(self):
        identifier = self.receive()
        stale = self.archive.attempts / '.pending-fixture'
        stale.mkdir()
        verify = Mock()
        with self.assertRaisesRegex(PermissionError, 'authorization_changed'):
            self.receive(reverify_existing=True, verify=verify, commit_receipt=lambda _: False)
        verify.assert_called_once()
        self.assertFalse(stale.exists())
        destination = self.archive.attempts / '19' / identifier
        compressed = subprocess.check_output(['zstd', '-qc'], input=b'?' * len(PAYLOAD))
        (destination / 'payload.jsonl.zst').write_bytes(compressed)
        with self.assertRaisesRegex(ValueError, 'Stored recording checksum differs'):
            self.receive(reverify_existing=True, verify=verify)
        verify.assert_called_once()

    def test_reconciliation_skips_unknown_names_and_resumes_pending_deletion(self):
        for attempt, chunk in (('invalid-attempt', 'b' * 64), ('19', 'invalid-chunk')):
            directory = self.archive.attempts / attempt / chunk
            directory.mkdir(parents=True)
            (directory / research_archive.RECEIPT_PENDING).touch()
        lookup = Mock()
        self.assertFalse(self.archive.reconcile_receipt(lookup, clock=lambda: time.time() + 301))
        lookup.assert_not_called()
        tombstone = self.archive.audit / 'deleted-91.json'
        tombstone.write_text('{"attempt_id":91,"actor_id":7,"status":"pending"}')
        self.archive.delete(91, actor_id=7, now=NOW)
        self.assertEqual(json.loads(tombstone.read_text())['status'], 'deleted')
        with self.assertRaisesRegex(KeyError, 'Recording not found'):
            self.archive.delete(92, actor_id=7, now=NOW)

    def test_definitive_commits_clear_pending_markers_on_first_delivery_and_retry(self):
        for value in (0, True, 2**63):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'Invalid recording identifier'):
                self.archive.delete(value, actor_id=7)
        commit = Mock(return_value=True)
        chunk = self.receive(commit_receipt=commit)
        directory = self.archive.attempts / '19' / chunk
        marker = directory / research_archive.RECEIPT_PENDING
        self.assertFalse(marker.exists())
        marker.touch()
        self.assertEqual(self.receive(commit_receipt=commit), chunk)
        self.assertFalse(marker.exists())
        self.assertEqual([call.args for call in commit.call_args_list], [(chunk,), (chunk,)])
