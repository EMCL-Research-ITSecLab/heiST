"""Shared authoring setup for disposable database tests."""
import tempfile
from unittest.mock import Mock
from tests.test_challenge_definition import exercise
from .web import PublicApiFixture


class AuthoringFixture(PublicApiFixture):
    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.app.config['DATA_ROOT'] = temporary.name
        self.update_user('is_admin=TRUE')
        self.platform = Mock()
        self.platform.request.side_effect = self.operation
        self.app.extensions['internal_client_factory'] = lambda: self.platform
        self.sql("INSERT INTO disk_files(user_id,display_name,proxmox_filename) VALUES (%s,'Debian',%s)", (self.user_id,self.username+'.ova'))
        self.value = exercise()
        self.value['name'] = self.username+' exercise'

    def operation(self, name, payload):
        if name == 'import_templates':
            self.sql('UPDATE challenge_templates SET ready_to_launch=TRUE WHERE id=%s', (payload['challenge_template_id'],))
        return {'success': True}

    def create(self):
        self.login()
        result = self.request('admin/challenges', 'POST', json=self.value)
        self.assertEqual(result.status_code, 201, result.json)
        return result.json['id']
