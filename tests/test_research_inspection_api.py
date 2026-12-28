"""Check the inspection API's bounded storage protocol and subject authorization."""
from contextlib import contextmanager
import json
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from flask import Flask

from heist.api.public import research_inspection
from heist.api.public.errors import ApiError

CHUNK = 'f' * 64
PAGE = {'kind': 'host-events', 'rows': [{'number': 1}], 'next_offset': None}


class ResearchInspectionApiTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config.update(RESEARCH_INSPECT_SSH_CONFIG='/fixture/known-ssh.conf', RESEARCH_CATALOG_ENABLED=True)
        self.repo = Mock()
        self.repo.scalar.return_value = 91
        self.admin = self.enterContext(patch.object(research_inspection, 'require_admin', return_value={'id': 8}))
        self.viewer = self.enterContext(patch.object(research_inspection, 'require_user', return_value={'id': 7}))
        self.enterContext(patch.object(research_inspection, 'repository', return_value=self.repo))
        self.limit = self.enterContext(patch.object(research_inspection, 'rate_limit'))

    @contextmanager
    def failure(self, status):
        with self.assertRaises(ApiError) as error:
            yield
        self.assertEqual(error.exception.status, status)

    def test_catalog_authorization_pagination_and_loss_fields(self):
        records = [
            {'chunk_id': f'{index:064x}', 'source_id': index + 1, 'records': 2,
             'dropped': None if index == 0 else index}
            for index in range(21)
        ]
        for length in (0, 20, 21):
            self.repo.call.return_value = records[:length]
            with self.subTest(length=length), self.app.test_request_context('/?kind=host-events&before=' + CHUNK):
                response = research_inspection.inspection('91', live=False)['data']
            self.assertEqual(len(response['chunks']), min(length, 20))
            self.assertEqual(response['next_before'], records[19]['chunk_id'] if length > 20 else None)
            if length:
                self.assertEqual(response['chunks'][0], records[0] | {'source_id': '1', 'records': '2'})
                self.assertEqual(response['chunks'][1]['dropped'], '1')
        self.repo.call.assert_called_with('web_research_inspection_chunks', 7, 91, False, 'host-events', CHUNK)
        self.limit.assert_called_with('research-inspect', '7', 100)
        self.admin.assert_not_called()

    def test_host_activity_returns_only_the_page_for_the_still_authorized_assignment(self):
        with patch.object(research_inspection, '_read', return_value=PAGE) as read:
            self.repo.scalar.side_effect = [91, 91, 91, 92]
            self.app.config['RESEARCH_CATALOG_ENABLED'] = False
            for applies in (True, False):
                with self.app.test_request_context('/?offset=2&protocol=tcp&port=443&address=192.0.2.1'):
                    if applies:
                        self.assertEqual(research_inspection.inspection('101', live=True, chunk=CHUNK),
                                         {'success': True, 'data': PAGE})
                    else:
                        with self.failure(404):
                            research_inspection.inspection('101', live=True, chunk=CHUNK)
            read.assert_called_with('/fixture/known-ssh.conf', {
                'actor_id': 8, 'subject_id': 101, 'live': True, 'chunk': CHUNK, 'offset': 2,
                'filter': {'port': '443', 'protocol': 'tcp', 'address': '192.0.2.1'},
            })
        self.viewer.assert_not_called()

    def test_rejects_unavailable_or_invalid_subjects_before_contacting_storage(self):
        with (
            self.app.test_request_context('/', headers={'Sec-Fetch-Site': 'cross-site'}),
            self.failure(403),
        ):
            research_inspection.inspection('91', live=False)
        self.app.config['RESEARCH_CATALOG_ENABLED'] = False
        with self.app.test_request_context('/'), self.failure(404):
            research_inspection.inspection('91', live=False)
        self.app.config['RESEARCH_CATALOG_ENABLED'] = True
        with patch.object(research_inspection, '_read') as read:
            for path, chunk in (('/?offset=-1', CHUNK), ('/?offset=2147483647', CHUNK),
                                ('/?port=65536', CHUNK), ('/', 'not-an-identifier')):
                with self.subTest(path=path, chunk=chunk), self.app.test_request_context(path), self.failure(400):
                    research_inspection.inspection('91', live=False, chunk=chunk)
            self.repo.scalar.return_value = None
            with self.app.test_request_context('/'), self.failure(404):
                research_inspection.inspection('91', live=False)
            read.assert_not_called()

    def worker(self, data, status):
        process = subprocess.Popen(
            [sys.executable, '-c', f'import sys; sys.stdin.buffer.readline(); sys.stdout.buffer.write({data!r}); sys.exit({status})'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        self.addCleanup(self.reap_worker, process)
        return process

    @staticmethod
    def reap_worker(process):
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        process.stdout.close()
        process.stdin.close()

    def test_storage_protocol_rejects_unconfirmed_oversized_and_invalid_pages(self):
        for value, code, limit, error in (
            (PAGE, 0, 1024, None),
            ({'denied': True}, 0, 1024, 404),
            (PAGE, 1, 1024, 503),
            (PAGE, 0, 2, 503),
            ([], 0, 1024, 503),
            (PAGE | {'rows': None}, 0, 1024, 503),
            (PAGE | {'rows': [{}] * 101}, 0, 1024, 503),
            (PAGE | {'kind': 'unknown'}, 0, 1024, 503),
            ({'kind': 'host-events'}, 0, 1024, 503),
        ):
            with self.subTest(value=value, limit=limit, code=code):
                process = self.worker(json.dumps(value).encode(), code)
                with (
                    patch.object(research_inspection, 'storage_command', return_value=process),
                    patch.object(research_inspection, 'MAX_RESPONSE', limit),
                ):
                    if error:
                        with self.failure(error):
                            research_inspection._read('/fixture/known-ssh.conf', {'actor_id': 7})
                    else:
                        self.assertEqual(research_inspection._read('/fixture/known-ssh.conf', {'actor_id': 7}), PAGE)
                self.assertTrue(process.stdout.closed)

    def test_storage_timeout_closes_the_worker_and_returns_a_service_error(self):
        process = self.worker(b'', 0)
        with (
            patch.object(research_inspection, 'storage_command', return_value=process),
            patch.object(research_inspection.select, 'select', return_value=([], [], [])),
            self.failure(503),
        ):
            research_inspection._read('/fixture/known-ssh.conf', {'actor_id': 7})
        self.assertIsNotNone(process.poll())
        self.assertTrue(process.stdout.closed)
