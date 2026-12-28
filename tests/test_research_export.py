"""Validate the storage-side export contract and its failure boundaries."""
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

from heist.monitoring import research_export


ACTOR = 7
ATTEMPT = 91
REQUEST = {'actor_id': ACTOR, 'attempt_id': ATTEMPT}


class ResearchExportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.payload = b'{"kind":"process","summary":"fixture"}\n'
        self.chunk = self.store_chunk()
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.cursor.fetchone.return_value = (True,)
        self.cursor.fetchall.return_value = [self.chunk]

    def store_chunk(self, *, kind='host-events', capacity=None, encoded=None):
        metadata = {'kind': kind, 'bytes': capacity if capacity is not None else len(self.payload),
                    'participants': [{'user_id': ACTOR, 'preference_revision': 1}]}
        manifest = json.dumps(metadata, sort_keys=True).encode()
        identifier = sha256(manifest).hexdigest()
        source = self.root / 'attempts' / str(ATTEMPT) / identifier
        source.mkdir(parents=True, exist_ok=True)
        (source / 'manifest.json').write_bytes(manifest + b'\n')
        if encoded is None:
            encoded = subprocess.check_output(['zstd', '-qc'], input=self.payload)
        extension = research_export.KINDS[kind]
        (source / f'payload.{extension}.zst').write_bytes(encoded)
        (source / 'storage.json').write_text(json.dumps({'bytes': len(encoded),
                                                         'sha256': sha256(encoded).hexdigest()}))
        return identifier, kind, metadata['bytes']

    def export(self, output, **overrides):
        return research_export.export(self.connection, self.root, REQUEST | overrides, output)

    def test_archive_has_verified_payload_and_private_fields_are_removed(self):
        with tempfile.TemporaryFile() as output:
            self.export(output)
            output.seek(0)
            self.assertEqual(output.readline(), b'OK\n')
            unpacked = subprocess.check_output(['zstd', '-qdc'], input=output.read())
        identifier, _, _ = self.chunk
        with tarfile.open(fileobj=io.BytesIO(unpacked), mode='r:') as archive:
            self.assertEqual(archive.getnames(), ['attempt.json', f'{identifier}/manifest.json',
                                                  f'{identifier}/payload.jsonl'])
            self.assertEqual(json.load(archive.extractfile('attempt.json')),
                             {'schema': 1, 'attempt_id': str(ATTEMPT), 'chunks': 1})
            self.assertNotIn('participants', json.load(archive.extractfile(f'{identifier}/manifest.json')))
            self.assertEqual(archive.extractfile(f'{identifier}/payload.jsonl').read(), self.payload)
        self.assertEqual(self.cursor.fetchone.call_count, 3)

    def test_probe_rechecks_authorization_without_starting_an_audited_export(self):
        output = io.BytesIO()
        self.export(output, probe=True)
        self.assertEqual(output.getvalue(), b'OK\n')
        self.cursor.execute.assert_called_once_with('SELECT api.research_export_authorized(%s,%s)', (ACTOR, ATTEMPT))
        with patch.object(research_export, 'which', return_value=None):
            with self.assertRaisesRegex(OSError, 'compressor unavailable'):
                self.export(io.BytesIO(), probe=True)
        self.cursor.fetchone.return_value = (False,)
        with self.assertRaises(PermissionError):
            self.export(io.BytesIO(), probe=True)

    def test_invalid_requests_and_empty_recordings_never_send_success(self):
        for changes in ({'probe': False}, {'path': '/tmp/unknown'}, {'attempt_id': -1}):
            output = io.BytesIO()
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.export(output, **changes)
            self.assertEqual(output.getvalue(), b'')
        self.cursor.execute.assert_not_called()
        self.cursor.fetchall.return_value = []
        output = io.BytesIO()
        with self.assertRaises(PermissionError):
            self.export(output)
        self.assertEqual(output.getvalue(), b'')

    def test_authority_revoked_during_export_aborts_the_encoder(self):
        self.cursor.fetchone.side_effect = [(True,), (False,)]
        with tempfile.TemporaryFile() as output, self.assertRaisesRegex(PermissionError, 'changed'):
            self.export(output)

    def test_index_and_storage_metadata_are_required_before_success(self):
        identifier, kind, size = self.chunk
        directory = self.root / 'attempts' / str(ATTEMPT) / identifier
        for chunk, error in (
            (('bad', kind, size), 'Invalid verified chunk'),
            ((identifier, 'packets', size), 'index disagrees'),
            ((identifier, kind, size - 1), 'index disagrees'),
        ):
            self.cursor.fetchall.return_value = [chunk]
            output = io.BytesIO()
            with self.subTest(chunk=chunk), self.assertRaisesRegex(ValueError, error):
                self.export(output)
            self.assertEqual(output.getvalue(), b'')
        self.cursor.fetchall.return_value = [self.chunk]
        artifact = directory / 'payload.jsonl.zst'
        artifact.write_bytes(artifact.read_bytes() + b'x')
        with self.assertRaisesRegex(ValueError, 'size differs'):
            self.export(io.BytesIO())
        (directory / 'manifest.json').write_bytes(b'tampered manifest')
        with self.assertRaisesRegex(ValueError, 'Invalid stored manifest'):
            self.export(io.BytesIO())

    def test_checksum_and_unexpected_decompressed_length_abort_publication(self):
        identifier, _, size = self.chunk
        artifact = self.root / 'attempts' / str(ATTEMPT) / identifier / 'payload.jsonl.zst'
        artifact.write_bytes(b'\x00' * artifact.stat().st_size)
        with tempfile.TemporaryFile() as output, self.assertRaisesRegex(ValueError, 'checksum differs'):
            self.export(output)
        for capacity, error in ((size - 1, ValueError), (size + 1, OSError)):
            with self.subTest(capacity=capacity):
                self.cursor.fetchall.return_value = [self.store_chunk(capacity=capacity)]
                with tempfile.TemporaryFile() as output, self.assertRaises(error):
                    self.export(output)

    def test_encoder_failure_is_not_reported_as_a_complete_archive(self):
        encoder = MagicMock()
        encoder.__enter__.return_value = encoder
        encoder.stdin = io.BytesIO()
        encoder.wait.return_value = 1
        transport = research_export._transport_process

        def spawn(arguments, **settings):
            return encoder if '-19' in arguments else transport(arguments, **settings)

        with patch.object(research_export, '_transport_process', side_effect=spawn):
            with self.assertRaisesRegex(ValueError, 'compression failed'):
                self.export(io.BytesIO())
        encoder.kill.assert_called_once()

    def test_cli_accepts_one_bounded_request_and_closes_the_database(self):
        argv = ['--environment', 'fixture.env', '--directory', str(self.root)]
        frame = json.dumps(REQUEST | {'probe': True}).encode() + b'\n'
        for body, enabled, expected in ((frame, '1', 0), (b'{}', '1', 1),
                                       (b'x' * 1025 + b'\n', '1', 1), (frame, '0', 1)):
            with self.subTest(enabled=enabled, expected=expected, size=len(body)):
                output = io.BytesIO()
                connection = self.connection
                connection.close.reset_mock()
                stderr = io.StringIO()
                with (
                    patch.object(research_export, 'configuration', return_value={'HEIST_RESEARCH_EXPORT_ENABLED': enabled}),
                    patch.object(research_export, 'connect', return_value=connection) as connect,
                    patch.object(research_export, 'signal', Mock()),
                    patch.object(sys, 'stdin', Mock(buffer=io.BytesIO(body))),
                    patch.object(sys, 'stdout', Mock(buffer=output)),
                    patch.object(sys, 'stderr', stderr),
                ):
                    self.assertEqual(research_export.main(argv), expected)
                if expected == 0:
                    self.assertEqual(output.getvalue(), b'OK\n')
                    connection.close.assert_called_once()
                else:
                    connect.assert_not_called()
                    self.assertEqual(stderr.getvalue(), 'Research export unavailable\n')

    def test_module_entrypoint_refuses_a_disabled_export(self):
        environment = self.root / 'fixture.env'
        environment.write_text('HEIST_RESEARCH_EXPORT_ENABLED=0\n')
        environment.chmod(0o600)
        result = subprocess.run(
            [sys.executable, '-m', 'heist.monitoring.research_export',
             '--environment', str(environment), '--directory', str(self.root)],
            input=b'{}\n', capture_output=True, timeout=10,
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, b'', b'Research export unavailable\n'))
