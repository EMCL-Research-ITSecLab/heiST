"""Check the sender and restricted storage database configuration."""
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from heist.monitoring import research_sender, research_storage_db
from heist.monitoring.research_receiver import read_manifest
from tests.test_research_receiver import host_recording


class ResearchStorageTransportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_sender_cli_round_trips_one_closed_segment_or_rejects_it(self):
        manifest, payload = host_recording(datetime(2026, 1, 1, tzinfo=timezone.utc))
        source = self.root / 'events.jsonl'
        source.write_bytes(payload)
        metadata = self.root / 'manifest.json'
        metadata.write_text(json.dumps(manifest))
        command = [sys.executable, '-m', 'heist.monitoring.research_sender',
                   '--manifest', str(metadata), '--payload', str(source)]
        result = subprocess.run(command, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, b''))
        stream = io.BytesIO(result.stdout)
        self.assertEqual(read_manifest(stream), manifest)
        self.assertEqual(subprocess.check_output(['zstd', '-qdc'], input=stream.read()), payload)

        source.write_bytes(b'?' * len(payload))
        rejected = subprocess.run(command, capture_output=True, timeout=10)
        self.assertEqual((rejected.returncode, rejected.stdout, rejected.stderr),
                         (1, b'', b'Research chunk could not be sent\n'))

    def test_sender_validates_file_type_size_and_header_before_writing(self):
        manifest, payload = host_recording(datetime(2026, 1, 1, tzinfo=timezone.utc))
        source = self.root / 'events.jsonl'
        source.write_bytes(payload)
        metadata = self.root / 'manifest.json'
        metadata.write_text(json.dumps(manifest))
        link = self.root / 'link'
        link.symlink_to(source)
        for supplied in (link, self.root / 'missing', self.root):
            with self.subTest(path=supplied.name):
                output = io.BytesIO()
                with self.assertRaisesRegex(ValueError, 'does not match'):
                    research_sender.send(metadata, supplied, output)
                self.assertEqual(output.getvalue(), b'')
        source.write_bytes(payload + b'x')
        with self.assertRaisesRegex(ValueError, 'does not match'):
            research_sender.send(metadata, source, io.BytesIO())
        source.write_bytes(payload)
        with patch.object(research_sender, 'MAX_CHUNK', len(payload) - 1):
            with self.assertRaisesRegex(ValueError, 'does not match'):
                research_sender.send(metadata, source, io.BytesIO())
        metadata.write_bytes(b' ' * research_sender.HEADER_LIMIT)
        with self.assertRaisesRegex(ValueError, 'manifest exceeds'):
            research_sender.send(metadata, source, io.BytesIO())

    def test_configuration_requires_a_private_owned_regular_file(self):
        environment = self.root / 'storage.env'
        environment.write_text('DB_USER=heist_storage\n')
        environment.chmod(0o600)
        self.assertEqual(research_storage_db.configuration(environment), {'DB_USER': 'heist_storage'})
        link = self.root / 'link.env'
        link.symlink_to(environment)
        for path in (link, self.root, self.root / 'missing'):
            with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, 'private storage worker'):
                research_storage_db.configuration(path)
        with patch.object(research_storage_db, 'os', Mock(geteuid=lambda: environment.stat().st_uid + 1)):
            with self.assertRaisesRegex(ValueError, 'private storage worker'):
                research_storage_db.configuration(environment)
        environment.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'private storage worker'):
            research_storage_db.configuration(environment)

    def test_connection_requires_a_restricted_login_and_verifies_the_database_identity(self):
        ca = self.root / 'ca.pem'
        ca.touch()
        settings = {'DB_USER': 'heist_storage', 'DB_HOST': 'storage.example.invalid', 'DB_NAME': 'heist',
                    'DB_PORT': '5433', 'DB_PASSWORD': 'fixture-only', 'DB_SSL_ROOT_CERT': str(ca)}
        with patch('psycopg2.connect') as connect:
            for changes in ({'DB_USER': 'postgres'}, {'DB_PASSWORD': ''}, {'DB_SSL_ROOT_CERT': 'relative.pem'},
                            {'DB_SSL_ROOT_CERT': str(self.root / 'missing')}):
                with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, 'restricted database login'):
                    research_storage_db.connect(settings | changes)
            connect.assert_not_called()
            self.assertIs(research_storage_db.connect(settings), connect.return_value)
            connect.assert_called_once_with(
                host='storage.example.invalid', dbname='heist', user='heist_storage', port=5433,
                password='fixture-only', connect_timeout=5, sslmode='verify-full', sslrootcert=str(ca),
                options='-c statement_timeout=15000 -c lock_timeout=5000',
            )
