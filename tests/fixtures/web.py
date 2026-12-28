"""Authenticated Flask test clients connected to the restricted database role."""
from contextlib import closing

from heist.api.public import create_app
from heist.api.public.repository import Repository
from .postgres import DatabaseFixture


class PublicApiFixture(DatabaseFixture):
    def setUp(self):
        super().setUp()
        self.app = create_app({'TESTING': True, 'WEB_SESSION_SECRET': 'a'*64, 'LECTURE_SIGNUP_TOKEN':'test-lecture-code',
                               'IMPRINT_URL':'https://example.invalid/impressum','PRIVACY_URL':'https://example.invalid/privacy','TERMS_URL':'https://example.invalid/terms','LEGAL_VERSION':'test-policy-1'},
                              repository_factory=lambda: Repository(lambda: self.psycopg2.connect(**self.api_settings)), clock=lambda: self.now)
        self.client = self.app.test_client()
        self.client.environ_base['REMOTE_ADDR'] = '192.0.2.'+str(self.user_id % 250 + 1)
        self.token = None

    def request(self, path, method='GET', **kwargs):
        headers = kwargs.pop('headers', {})
        if method != 'GET' and self.token:
            headers = {'X-CSRF-Token': self.token, **headers}
        response = self.client.open('/api/'+path, method=method, base_url='https://localhost', headers=headers, **kwargs)
        if response.is_json and response.json.get('csrf_token'):
            self.token = response.json['csrf_token']
        return response

    def bootstrap(self):
        result = self.request('session')
        self.assertEqual(result.status_code, 200)
        self.token = result.json['data']['csrf_token']
        return result

    def login(self):
        self.bootstrap()
        result = self.request('login', 'POST', json={'username': self.username, 'password': 'legacy-password'})
        self.assertEqual(result.status_code, 200, result.json)
        return result

    def update_user(self, assignments):
        with closing(self.psycopg2.connect(**self.settings)) as connection:
            connection.autocommit = True
            with connection.cursor() as cursor:
                cursor.execute('UPDATE users SET '+assignments+' WHERE id=%s', (self.user_id,))
