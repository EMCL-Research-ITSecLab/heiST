"""Shared administration setup for disposable database tests."""
import tempfile
from unittest.mock import Mock
from heist.platform.administration import Administration
from heist.platform.jobs.journal import Journal
from .instance import InstanceFixture


class AdministrationFixture(InstanceFixture):
    def setUp(self):
        super().setUp()
        self.sql('UPDATE users SET running_challenge=%s WHERE id=%s',(self.instance,self.user_id))
        self.grade=self.sql('INSERT INTO completed_challenges(user_id,challenge_template_id,completed_at) VALUES (%s,%s,CURRENT_TIMESTAMP) RETURNING id',(self.user_id,self.template))[0][0]
        self.admin=self.sql("SELECT id FROM api.create_user(%s,%s,%s,%s,'127.0.0.1')",('adm_'+self.username,'adm_'+self.username+'@example.invalid',self.old_hash,self.legacy_salt))[0][0]
        self.sql('UPDATE users SET is_admin=TRUE WHERE id=%s',(self.admin,))
        self.temporary=tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.journal=Journal(self.temporary.name)
        self.stop=Mock(side_effect=self.release)
        self.teardown=Mock(side_effect=lambda identifier,**kwargs:self.sql('DELETE FROM challenges WHERE id=%s',(identifier,)))
        self.launch=Mock(return_value=[])
        self.service=Administration(lambda:self.psycopg2.connect(**self.settings),self.journal,stop=self.stop,teardown=self.teardown,launch=self.launch,status=Mock(return_value='running'))

    def release(self,user,*,expected_challenge_id):
        changed=self.sql('UPDATE users SET running_challenge=NULL WHERE id=%s AND running_challenge=%s RETURNING id',(user,expected_challenge_id))
        if changed:self.sql("UPDATE challenges SET lifecycle_state='EXPIRED',pre_assigned_user_id=NULL WHERE id=%s",(expected_challenge_id,))
        return bool(changed)
