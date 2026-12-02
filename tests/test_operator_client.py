"""Prepared-request contracts for operator imports against the Flask upload protocol."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import requests
from requests.adapters import BaseAdapter

from tools.challenges.get_authenticated_session import get_authenticated_session
from tools.challenges.upload_ova_file import ArtifactPending, upload_ova_file
from tools.challenges.client import request


class BrowserAPI(BaseAdapter):
    def __init__(self):
        self.calls = []
        self.timeouts = []
        self.chunks = []
        self.state = 'READY'
        self.redirect = False

    def send(self, prepared, **kwargs):
        self.calls.append(prepared)
        self.timeouts.append(kwargs['timeout'])
        response = requests.Response()
        response.request = prepared
        response.status_code = 200
        response.headers['Content-Type'] = 'application/json'
        path = urlsplit(prepared.url).path
        assert kwargs['verify'] == '/trusted/fixture-ca.pem'
        if self.redirect:
            response.status_code = 302
            response.headers['Location'] = 'https://other.invalid/steal'
            result = {}
        elif path == '/api/session':
            result = {'success': True, 'data': {'csrf_token': 'a'*64}}
        elif path == '/api/login':
            assert prepared.headers['X-CSRF-Token'] == 'a'*64
            assert prepared.headers['Origin'] == 'https://heist.invalid'
            result = {'success': True, 'csrf_token': 'b'*64}
        else:
            assert prepared.headers['X-CSRF-Token'] == 'b'*64
            result = {'success': True}
            if path == '/api/admin/artifacts':
                result['data'] = {'limits': {'MAX_FILE_SIZE': 100}}
            elif path == '/api/admin/artifact-uploads':
                response.status_code = 201
                result['data'] = {'id': 'c'*32, 'chunk_bytes': 5}
            elif '/chunks/' in path:
                assert prepared.method == 'PUT'
                assert prepared.headers['Content-Type'] == 'application/octet-stream'
                self.chunks.append(prepared.body)
            elif path.endswith('/seal'):
                response.status_code = 202
                result['data'] = {'state': 'SEALED'}
            elif path == '/api/admin/artifact-uploads/'+'c'*32:
                result['data'] = {'state': self.state, 'artifact_id': 17}
        response._content = json.dumps(result).encode()
        return response

    def close(self):
        pass


class OperatorClientTests(unittest.TestCase):
    def setUp(self):
        self.adapter = BrowserAPI()
        self.session = requests.Session()
        self.session.mount('https://', self.adapter)
        with patch('requests.Session', return_value=self.session):
            self.client = get_authenticated_session('operator', 'test-only', base_url='https://heist.invalid', ca_file='/trusted/fixture-ca.pem')
        self.addCleanup(self.session.close)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.image = Path(self.temporary.name)/'fixture.ova'
        self.image.write_bytes(b'abcdefghijkl')

    def test_rotated_csrf_raw_server_sized_chunks_and_confirmed_publication(self):
        self.assertEqual(upload_ova_file(self.image, self.client), 17)
        self.assertEqual(self.adapter.chunks, [b'abcde', b'fghij', b'kl'])
        self.assertEqual([call.method for call in self.adapter.calls], ['GET','POST','GET','POST','PUT','PUT','PUT','POST','GET'])
        self.assertTrue(all('/api/' in call.url for call in self.adapter.calls))
        seal = next(i for i, call in enumerate(self.adapter.calls) if call.url.endswith('/seal'))
        self.assertEqual(self.adapter.timeouts[seal], (10, 1800))

    def test_sealing_does_not_report_success_or_start_another_upload_on_timeout(self):
        self.adapter.state = 'PROCESSING'
        ticks = iter([0, 2])
        with self.assertRaisesRegex(ArtifactPending, 'inspect this receipt'):
            upload_ova_file(self.image, self.client, timeout=1, clock=lambda: next(ticks))
        self.assertEqual(sum(call.url.endswith('/api/admin/artifact-uploads') for call in self.adapter.calls), 1)
        self.assertEqual(sum(call.url.endswith('/seal') for call in self.adapter.calls), 1)

    def test_yaml_alias_and_published_artifact_use_the_same_canonical_filename(self):
        from tools.challenges.yaml_parser import yaml_to_create_challenge_form_data
        path=Path(self.temporary.name)/'exercise.yaml'
        path.write_text('ctf:\n  vms:\n    portal:\n      ova_name: portal-base\n')
        definition=yaml_to_create_challenge_form_data(path)
        upload_ova_file(self.image,self.client,target_filename='portal-base')
        created=next(call for call in self.adapter.calls if call.method=='POST' and call.url.endswith('/api/admin/artifact-uploads'))
        self.assertEqual(json.loads(created.body)['name'],json.loads(definition['vms'])[0]['ova_name'])
        self.assertEqual(json.loads(created.body)['name'],'portal-base.ova')

    def test_redirects_and_invalid_paths_cannot_forward_operator_credentials(self):
        self.adapter.redirect = True
        before = len(self.adapter.calls)
        with self.assertRaisesRegex(RuntimeError, 'HTTP 302'):
            request(self.client, 'POST', '/api/admin/challenges', json={})
        self.assertEqual(len(self.adapter.calls), before+1)
        self.assertTrue(all(urlsplit(call.url).hostname == 'heist.invalid' for call in self.adapter.calls))
        for path in ('https://evil.invalid/api/test','/api/../admin','/api/%2e%2e/admin'):
            with self.assertRaises(ValueError):request(self.client,'POST',path,json={})
        self.client.verify = False
        with self.assertRaisesRegex(ValueError, 'TLS'):request(self.client,'GET','/api/session')

    def test_update_stages_an_image_then_rebuilds_before_retiring_old_images(self):
        from tools.challenges.update_challenge import update_challenge

        config = Path(self.temporary.name)/'challenge.yaml'
        config.write_text('''ctf:
  name: Fixture
  description: Updated fixture
  category: misc
  difficulty: easy
  vms:
    target: {ova_name: fixture, ova_path: fixture.ova, domain_name: fixture.test}
  subnets:
    lab: {accessible: true, attached_vms: [target]}
  flags:
    first: {flag: fixture-flag, points: 10}
''')
        current = {'data': {'fingerprint': 'a'*64, 'retired': False, 'instances': 0, 'definition': {
            'isActive': True, 'vms': [{'name': 'target', 'id': 42}], 'flags': [{'flag': 'fixture-flag', 'id': 43}],
        }}, 'ovas': []}
        module = 'tools.challenges.update_challenge'
        with patch(module+'.request', side_effect=[current, RuntimeError('import failed')]) as api, \
                patch(module+'.upload_ova_file', return_value=17), patch('builtins.print'):
            with self.assertRaisesRegex(RuntimeError, 'import failed'):
                update_challenge(self.client, 7, config)
            self.assertEqual([call.args[1] for call in api.call_args_list], ['GET', 'POST'])

        result = {'data': {'template_id': 7, 'availability': 'active', 'obsolete_artifact_ids': [11]}}
        with patch(module+'.request', side_effect=[current, result, {'success': True}]) as api, \
                patch(module+'.upload_ova_file', return_value=17) as upload, patch('builtins.print'):
            update_challenge(self.client, 7, config)
            self.assertEqual([call.args[1] for call in api.call_args_list], ['GET', 'POST', 'DELETE'])
            self.assertEqual(api.call_args.args[2], '/api/admin/artifacts/11')
            sent = api.call_args_list[1].kwargs['json']
            self.assertEqual(sent['expected'], 'a'*64)
            self.assertTrue(sent['definition']['isActive'])
            self.assertEqual(sent['definition']['flags'][0]['id'], 43)
            target = sent['definition']['vms'][0]
            self.assertEqual(target['id'], 42)
            self.assertEqual(upload.call_args.args[0], self.image)
            self.assertEqual(upload.call_args.kwargs['target_filename'], target['ova_name']+'.ova')
            self.assertNotEqual(target['ova_name'], 'fixture')
