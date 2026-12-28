"""Browser UI regressions against the production build with isolated HTTP API fixtures.
Run after npm --prefix frontend run build. No real challenge actions are invoked.
"""
from contextlib import ExitStack
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import threading
import unittest
from urllib.parse import urlsplit,parse_qs

ROOT = Path(__file__).resolve().parents[2]

UPLOAD_CHUNK = re.compile(r'admin/artifact-uploads/([0-9a-f]{32})/chunks/([0-9]+)')

class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if attachment := self.server.attachments.get(path):
            filename, content = attachment
            self.send_bytes(content, 'application/zstd', filename)
            return
        if not (ROOT / 'frontend/dist' / path.lstrip('/')).is_file():
            self.path = '/index.html'
        try:
            super().do_GET()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_PUT(self):
        endpoint = urlsplit(self.path).path.removeprefix('/api/')
        match = UPLOAD_CHUNK.fullmatch(endpoint)
        if not match:
            return self.send_error(404)
        length = self.headers.get('Content-Length', '')
        if not length.isascii() or not length.isdecimal() or not 1 <= int(length) <= 8192:
            return self.send_error(400)
        self.server.upload_chunks.append((match[1], int(match[2]), self.rfile.read(int(length))))
        self.send_bytes(b'{"success":true}', 'application/json')

    def send_bytes(self, content, media_type, filename=None):
        self.send_response(200)
        self.send_header('Content-Type', media_type)
        self.send_header('Content-Length', str(len(content)))
        if filename:
            self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args):
        pass


class BrowserFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        browser_name = os.environ.get('HEIST_BROWSER', 'chromium')
        if browser_name not in ('chromium', 'firefox', 'webkit'):
            raise ValueError('Unsupported HEIST_BROWSER')
        dist = ROOT / 'frontend/dist'
        if not (dist / 'index.html').is_file():
            raise RuntimeError('Build the production UI before running browser tests')
        with ExitStack() as cleanup:
            cls.server = cleanup.enter_context(ThreadingHTTPServer(
                ('127.0.0.1', 0), partial(Handler, directory=str(dist)),
            ))
            cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
            cls.thread.start()
            cleanup.callback(cls.thread.join)
            cleanup.callback(cls.server.shutdown)
            cls.origin = 'http://127.0.0.1:' + str(cls.server.server_port)
            cls.playwright = cleanup.enter_context(sync_playwright())
            cls.browser = getattr(cls.playwright, browser_name).launch()
            cleanup.callback(cls.browser.close)
            cls.resources = cleanup.pop_all()

    @classmethod
    def tearDownClass(cls):
        cls.resources.close()

    def setUp(self):
        self.context = self.browser.new_context(viewport={'width': 1440, 'height': 1000}, locale='en-GB', timezone_id='UTC', device_scale_factor=1)
        self.context.set_default_timeout(5000)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.role = 'guest'
        self.password_change = False
        self.failed = False
        self.mutations = []
        self.server.upload_chunks = []
        self.server.attachments = {}
        self.responses = {}
        self.requests = []
        self.context.route('**/*', self.local_requests)
        self.context.route('**/api/**', self.api)

    def local_requests(self, route):
        if route.request.url.startswith(self.origin + '/'):
            route.continue_()
        else:
            self.errors.append('Unexpected external request: ' + route.request.url)
            route.abort()

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [])

    def api(self, route):
        request = route.request
        if not request.url.startswith(self.origin + '/'):
            return self.local_requests(route)
        endpoint = urlsplit(request.url).path.removeprefix('/api/')
        self.requests.append((request.method, endpoint, request.url))
        if endpoint == 'profile/training-preference' and request.method == 'PUT':
            self.mutations.append((endpoint, request.post_data or '', request.headers))
            value={'success':True,'data':{'opted_out':json.loads(request.post_data)['opted_out'],'revision':2}}
            self.responses[endpoint]=value
            return route.fulfill(json=value)
        query = urlsplit(request.url).query
        if request.method == 'GET' and query and endpoint+'?'+query in self.responses:
            return route.fulfill(json=self.responses[endpoint+'?'+query])
        if request.method == 'GET' and endpoint in self.responses:
            return route.fulfill(json=self.responses[endpoint])
        if request.method=='GET' and endpoint.startswith('admin/instances/') and endpoint.endswith('/preview'):
            query=parse_qs(urlsplit(request.url).query)
            return route.fulfill(json={'success':True,'data':{'instance_id':int(endpoint.split('/')[2]),'name':'The Glass Directory',
                'state':'ACTIVE','user_id':2,'fingerprint':'a'*64,'action':query.get('action',[''])[0],
                'machines':[int(query['machine_id'][0])] if 'machine_id' in query else [100000101,100000102],
                'networks':[10,11],'guest_changes_lost':query.get('action',[''])[0] in ('rebuild','remove'),'grades_preserved':True}})
        if request.method == 'PUT' and UPLOAD_CHUNK.fullmatch(endpoint):
            # Capture binary chunks on the wire. WebKit's interception metadata
            # does not expose request bodies backed by a File or Blob.
            self.mutations.append((endpoint, '', request.headers))
            return route.continue_()
        if request.method in ('POST','PUT','PATCH','DELETE'):
            self.mutations.append((endpoint, request.post_data or '', request.headers))
            if endpoint == 'admin/settings/registration':
                change = json.loads(request.post_data)
                response = self.responses[endpoint]
                response['data'].update(enabled=change['enabled'],revision=change['revision']+1,
                                        changed_at='2026-11-01T10:05:00Z')
                return route.fulfill(json=response)
            if endpoint.startswith('admin/pools/'):
                change = json.loads(request.post_data)
                response = self.responses[endpoint]
                response['data'].update(pool_size=change['size'],pool_override=change['enabled'],
                                        pool_revision=change['expected_revision']+1)
                return route.fulfill(json=response)
            if endpoint == 'admin/research/collection':
                change = json.loads(request.post_data)
                response = self.responses[endpoint]
                for stream in response['data']['streams']:
                    if stream['kind'] == change['kind']:
                        if stream['revision'] != change['revision']:
                            return route.fulfill(status=409,json={'success':False,'message':'Collection settings changed.'})
                        stream.update(enabled=change['enabled'],revision=change['revision']+1,
                                      changed_at='2026-11-01T10:05:00Z')
                return route.fulfill(json=response)
            if endpoint == 'admin/research/retention/preview':
                return route.fulfill(json={'success':True,'data':{'affected':1,'sample':['91'],'fingerprint':'b'*64}})
            if endpoint == 'admin/research/retention':
                self.responses[endpoint]={'success':True,'data':{'days':json.loads(request.post_data)['days'],'revision':1}}
                return route.fulfill(json=self.responses[endpoint])
            if request.method == 'DELETE' and endpoint == 'research/attempts/91/recording':
                attempt = self.responses['research/attempts']['data']['attempts'][1]
                attempt.update(recording='pending', may_delete=False)
                return route.fulfill(status=202,json={'success':True,'data':{'state':'pending'}})
            if endpoint.startswith('admin/instances/'):
                return route.fulfill(json={'success':True,'data':{'job_id':'d'*32,'state':'QUEUED','scope':'user','resource':2}})
            match = re.fullmatch(r'admin/challenges/(\d+)/restore', endpoint)
            if match and request.method == 'POST':
                for challenge in self.responses.get('admin/challenges', {}).get('data', {}).get('challenges', []):
                    if str(challenge['id']) == match[1]:
                        challenge['marked_for_deletion'] = False
            if endpoint in ('login','signup'):
                self.role = 'student'
            if endpoint == 'reset-password':
                self.password_change = False
            if endpoint == 'logout':
                self.role = 'guest'
            if endpoint=='admin/artifact-uploads':
                return route.fulfill(status=201,json={'success':True,'data':{'id':'b'*32,'name':'fixture.ova','size':12,'guest_os':'linux','state':'RECEIVING','chunk_bytes':5}})
            if endpoint.endswith('/seal'):
                return route.fulfill(status=202,json={'success':True,'data':{'state':'SEALED'},'message':'Transfer complete. Validation is pending.'})
            return route.fulfill(json={'success': True, 'message': 'Changes saved.', 'redirect': '/dashboard'})
        if endpoint == 'site':
            return route.fulfill(json={'success':True,'data':{'registration_enabled':True,'legal':{'imprint_url':'https://example.invalid/impressum','privacy_url':'https://example.invalid/privacy','terms_url':'https://example.invalid/terms','version':'fixture-policy-v1'}}})
        if endpoint == 'session':
            return route.fulfill(json={'success': True, 'data': {'is_logged_in': self.role != 'guest', 'registration_enabled': True, 'legal': {'imprint_url':'https://example.invalid/impressum','privacy_url':'https://example.invalid/privacy','terms_url':'https://example.invalid/terms','version':'fixture-policy-v1'}, 'requires_password_change': self.password_change, 'csrf_token': 'a'*64, 'user': {'username': 'investigator', 'is_admin': self.role == 'admin', 'research_access': self.role in ('admin','research_viewer')}}})
        if self.failed:
            return route.fulfill(status=503, json={'success': False, 'message': 'Temporary service failure'})
        if endpoint == 'admin/operations':
            return route.fulfill(json={'success': True, 'data': {'database': 'ready', 'maintenance': False, 'source_version': '0.3.0', 'services': [{'unit': 'backend.service', 'state': 'active', 'detail': 'running'}], 'archive': {'status': 'stale', 'last_success_at': '2026-10-30T10:00:00Z'}, 'lifecycle': {'ACTIVE': 2}, 'release': {'version': '0.3.0'}, 'checked_at': '2026-10-30T11:00:00Z'}})
        if endpoint == 'admin/challenges/options':
            return route.fulfill(json={'success': True, 'ovas': [{'filename': 'fixture.ova'}]})
        if endpoint == 'challenge':
            return route.fulfill(json={'success': True, 'challenge': {'id': 1, 'name': 'Identity lab', 'description': '<script>window.injected=true</script>', 'is_active': True, 'flags_total': 2, 'challenge_status': {'challenge_status': 'running'}, 'remaining_seconds': 3600}})
        if endpoint=='admin/artifacts':
            return route.fulfill(json={'success':True,'data':{'ovas':[],'uploads':[],'limits':{'MAX_FILE_SIZE':10000,'CHUNK_SIZE':5}}})
        if endpoint=='profile/training-preference':
            return route.fulfill(json={'success':True,'data':{'opted_out':False,'revision':1}})
        data = {'challenges': [], 'stats': {}, 'pagination': {'total_pages': 1}, 'badges': [], 'activities': [], 'announcements': [], 'ovas': [], 'user': {}, 'profile': {}}
        route.fulfill(json={'success': True, 'data': data})

    def visit(self, path):
        self.page.goto(self.origin + path)
        main_heading = self.page.get_by_role('main').get_by_role('heading').first
        # A modal opened by a deep link hides the background from assistive technology.
        main_heading.or_(self.page.get_by_role('dialog')).first.wait_for()

