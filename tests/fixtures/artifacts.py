"""Shared artifacts setup for disposable database tests."""
from pathlib import Path
import tempfile
from .web import PublicApiFixture


class ArtifactFixture(PublicApiFixture):
    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.app.config['DATA_ROOT'] = temporary.name
        self.update_user('is_admin=TRUE')

    def create(self):
        self.login()
        value = self.request('admin/artifact-uploads', 'POST', json={'name': 'test.ova', 'size': 4, 'guest_os': 'linux'})
        self.assertEqual(value.status_code, 201, value.json)
        return 'admin/artifact-uploads/'+value.json['data']['id']
