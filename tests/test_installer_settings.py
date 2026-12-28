"""Private installer draft and administrator boundaries."""
import json
from pathlib import Path
import tempfile
import unittest

from dotenv import dotenv_values

from heist.api.internal import create_app
from heist.api.public.internal_client import InternalClient
from heist.installer.settings_draft import InstallerDraft
from heist.installer.settings_schema import FIELD_BY_NAME
from tests.fixtures.postgres import requires_postgres
from tests.fixtures.web import PublicApiFixture
from tests.test_image_pipeline import FlaskTransport


class InstallerSettingsDraftTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / 'installer.env'
        self.source.write_text('PROXMOX_HOST=installed.example\nPROXMOX_PASSWORD=baseline-secret\nEXTRA=keep\n')
        self.store = InstallerDraft(self.source, self.root / 'draft')

    def test_installer_schema_is_complete_and_credentials_are_hidden(self):
        data = self.store.describe()
        fields = {field['name']:field for section in data['sections'] for field in section['fields']}
        self.assertEqual(set(fields), FIELD_BY_NAME.keys())
        self.assertEqual(fields['PROXMOX_HOST']['value'], 'installed.example')
        for field in fields.values():
            if field['secret']:
                self.assertNotIn('value', field)
        self.assertTrue(fields['PROXMOX_PASSWORD']['configured'])
        self.assertNotIn('baseline-secret', json.dumps(data))
        self.assertNotIn('EXTRA', fields)

    def test_save_reset_and_export_keep_live_configuration_and_preserve_local_settings(self):
        original = self.source.read_bytes()
        data = self.store.save(7, 0, {'PROXMOX_HOST':'planned.example', 'PROXMOX_PASSWORD':'new "private" \\ value'})
        self.assertEqual(data['revision'], 1)
        self.assertEqual(data['updated_by'], 7)
        self.assertNotIn('new "private"', str(data))
        self.assertEqual(self.store.path.stat().st_mode & 0o777, 0o600)
        exported = self.root / 'review.env'
        self.store.export(exported)
        values = dotenv_values(exported, interpolate=False)
        self.assertEqual(values['PROXMOX_HOST'], 'planned.example')
        self.assertEqual(values['PROXMOX_PASSWORD'], 'new "private" \\ value')
        self.assertEqual(values['EXTRA'], 'keep')
        self.assertEqual(exported.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            self.store.export(exported)
        self.store.save(7, 1, {'PROXMOX_HOST':None})
        self.assertNotIn('PROXMOX_HOST', self.store.read()['changes'])
        self.assertEqual(self.source.read_bytes(), original)


@requires_postgres
class InstallerSettingsApiTests(PublicApiFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = root / 'installer.env'
        self.source.write_text('PROXMOX_PORT=8006\nPROXMOX_PASSWORD=old-private-setting\n')
        self.draft = root / 'draft'
        self.host = create_app({
            'BACKEND_AUTHENTICATION_TOKEN':'test-host-token',
            'OPERATION_DIRECTORY':root / 'operations',
            'INSTALLER_SETTINGS_SOURCE':self.source,
            'INSTALLER_SETTINGS_DRAFT':self.draft,
            'MAINTENANCE_FILE':root / 'maintenance',
        }, {'get_db_connection':lambda: self.psycopg2.connect(**self.settings)})
        self.app.extensions['internal_client_factory'] = lambda: InternalClient(
            'https://localhost', 'test-host-token', session=FlaskTransport(self.host))
        self.endpoint = 'admin/settings/installation'

    def test_current_admin_can_stage_changes_and_stale_mutations_are_rejected(self):
        self.assertEqual(self.request(self.endpoint).status_code, 401)
        self.login()
        self.assertEqual(self.request(self.endpoint).status_code, 403)
        self.update_user('is_admin=TRUE')
        before = self.request(self.endpoint)
        self.assertEqual(before.status_code, 200, before.json)
        self.assertIn('no-store', before.headers['Cache-Control'])
        value = {'revision':0,'changes':{'PROXMOX_PORT':'443','PROXMOX_PASSWORD':'private replacement'},'actor_id':-1}
        self.assertEqual(self.request(self.endpoint, 'PUT', json=value,
                                      headers={'X-CSRF-Token':'invalid'}).status_code, 403)
        saved = self.request(self.endpoint, 'PUT', json=value)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(saved.json['data']['updated_by'], self.user_id)
        self.assertEqual(saved.json['data']['revision'], 1)
        for marker in ('private replacement', 'old-private-setting'):
            self.assertNotIn(marker, saved.get_data(as_text=True))
        self.assertIn('8006', self.source.read_text())
        self.assertEqual(self.request(self.endpoint, 'PUT', json=value).status_code, 409)
        for changes in ({'PROXMOX_PORT':'70000'}, {'任意':'value'}, {'PROXMOX_PASSWORD':'secret\nnewline'}):
            reply = self.request(self.endpoint, 'PUT', json={'revision':1,'changes':changes})
            self.assertEqual(reply.status_code, 400, reply.json)
        self.update_user('is_admin=FALSE')
        self.assertEqual(self.request(self.endpoint, 'PUT', json=value).status_code, 403)
        reply = self.host.test_client().put('/'+self.endpoint, base_url='https://localhost',
            headers={'Authentication-Token':'test-host-token'}, json={**value, 'actor_id':self.user_id})
        self.assertEqual(reply.status_code, 403)
        self.assertEqual(InstallerDraft(self.source, self.draft).read()['revision'], 1)
