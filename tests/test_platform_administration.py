"""Administrator SQL, authority, journal and recovery contracts on a disposable DB."""
import os
import tempfile
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
from heist.platform.administration import Administration, AdminError
from heist.platform.jobs.journal import Journal, RecoveryRequired
from heist.security.passwords import verify_password
from tests import test_web_database as database
from tests import test_teardown_database as teardown_fixture


@unittest.skipUnless(os.environ.get('TEST_DATABASE_URL'),'Disposable PostgreSQL administrator connection required')
class PlatformAdministrationTests(unittest.TestCase):
    setUpClass=classmethod(database.WebDatabaseTests.setUpClass.__func__)
    tearDownClass=classmethod(database.WebDatabaseTests.tearDownClass.__func__)
    remove_database=classmethod(database.WebDatabaseTests.remove_database.__func__)
    sql=teardown_fixture.TeardownDatabaseTests.sql

    def setUp(self):
        teardown_fixture.TeardownDatabaseTests.setUp(self)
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

    def test_private_activity_rechecks_role_and_uses_database_machine_scope(self):
        activation = self.sql('''INSERT INTO instance_activations(challenge_id,user_id,attempt_id)
            VALUES (%s,%s,%s) RETURNING activated_at''',(self.instance,self.user_id,self.grade))[0][0]
        with patch('heist.monitoring.activity.read', return_value={'status':'ready'}) as read:
            with self.assertRaises(AdminError):self.service.activity(self.user_id,self.instance)
            read.assert_not_called()
            self.service.activity(self.admin,self.instance)
            expected=[v[0] for v in self.sql('SELECT id FROM machines WHERE challenge_id=%s ORDER BY id',(self.instance,))]
            self.assertEqual(read.call_args.args[1],expected)
            self.assertEqual(read.call_args.kwargs['assignment_start'],activation)
            read.reset_mock()
            with self.assertRaises(AdminError):self.service.activity(self.admin,2**62)
            read.assert_not_called()
            self.sql('UPDATE users SET is_admin=FALSE WHERE id=%s',(self.admin,))
            with self.assertRaises(AdminError):self.service.activity(self.admin)
            read.assert_not_called()

    def test_research_attempt_scope_survives_teardown_and_grant_revocation(self):
        self.sql('''INSERT INTO instance_activations(challenge_id,user_id,attempt_id)
            VALUES (%s,%s,%s)''', (self.instance, self.user_id, self.grade))
        repo = self.repo
        args = (self.user_id, None, '', 'all')
        self.assertFalse(repo.scalar('web_research_access', self.user_id))
        self.assertEqual(repo.call('web_research_attempts', *args), [])
        with self.assertRaises(self.psycopg2.errors.InsufficientPrivilege):
            repo.scalar('web_manage_research_grant', self.user_id, self.user_id, self.template, 'viewer', True)
        self.assertTrue(repo.scalar('web_manage_research_grant', self.admin, self.user_id,
                                    self.template, 'viewer', True))
        self.assertFalse(repo.scalar('web_manage_research_grant', self.admin, self.user_id,
                                     self.template, 'viewer', True))
        self.assertTrue(repo.scalar('web_research_access', self.user_id))
        other = self.sql("""INSERT INTO challenge_templates(name,category,difficulty,creator_id)
                            VALUES ('Unassigned exercise','web','easy',%s) RETURNING id""",
                         (self.admin,))[0][0]
        self.sql("""INSERT INTO research_attempts(attempt_id,instance_id,exercise_id,exercise_name,started_at)
                    VALUES (%s,%s,%s,'Unassigned exercise',CURRENT_TIMESTAMP)""",
                 (self.grade + 2**40, self.instance + 2**40, other))
        self.assertEqual([item['attempt_id'] for item in repo.call('web_research_attempts', *args)],
                         [self.grade])
        admin_rows = repo.call('web_research_attempts', self.admin, None, 'Unassigned exercise', 'all')
        self.assertEqual([item['attempt_id'] for item in admin_rows], [self.grade + 2**40])
        self.assertEqual(repo.call('web_research_attempts', self.user_id, None, '%', 'all'), [])
        self.sql("UPDATE challenges SET lifecycle_state='EXPIRED' WHERE id=%s", (self.instance,))
        self.assertEqual(self.sql('SELECT lifecycle_state FROM challenges WHERE id=%s',
                                  (self.instance,))[0][0], 'EXPIRED')
        self.sql('DELETE FROM challenges WHERE id=%s', (self.instance,))
        result = repo.call('web_research_attempts', self.user_id, None, '', 'ended')
        self.assertEqual(result[0]['attempt_id'], self.grade)
        self.assertIsNotNone(result[0]['ended_at'])
        self.assertTrue(repo.scalar('web_manage_research_grant', self.admin, self.user_id,
                                    self.template, 'viewer', False))
        self.assertEqual(repo.call('web_research_attempts', *args), [])
        self.assertTrue(self.sql('SELECT id FROM completed_challenges WHERE id=%s', (self.grade,)))

    def test_authenticated_research_receipt_binds_sources_and_current_preference(self):
        from contextlib import closing
        from heist.monitoring.research_archive import ResearchArchive
        from heist.monitoring.research_receiver import receive
        from heist.monitoring.research_inspect import inspect
        from tests.test_research_receiver import frame, host_recording

        for name, dmz in (('isolated', False), ('shared', True)):
            network_template = self.sql("""INSERT INTO network_templates
                (challenge_template_id,name,accessible,is_dmz) VALUES (%s,%s,TRUE,%s) RETURNING id""",
                (self.template, name, dmz))[0][0]
            self.sql("""INSERT INTO networks(network_template_id,challenge_id,subnet,host_device)
                VALUES (%s,%s,%s,%s)""", (network_template, self.instance, self.subnet, name))
        disk = self.sql("""INSERT INTO disk_files(user_id,display_name,proxmox_filename)
            VALUES (%s,'research fixture','research.ova') RETURNING id""", (self.user_id,))[0][0]
        template = self.sql("""INSERT INTO machine_templates
            (challenge_template_id,name,disk_file_id,cores,ram_gb)
            VALUES (%s,'research',%s,1,1) RETURNING id""", (self.template, disk))[0][0]
        machine = self.sql("""INSERT INTO machines(machine_template_id,challenge_id)
            VALUES (%s,%s) RETURNING id""", (template, self.instance))[0][0]
        from ipaddress import ip_network
        subnet = ip_network(self.subnet)
        guest = str(subnet[2])
        for device, address, mac in (
            ('isolated', guest, '02:00:00:00:00:02'),
            ('shared', str(subnet[3]), '02:00:00:00:00:03'),
        ):
            self.sql("""INSERT INTO network_connections (machine_id,network_id,client_mac,client_ip)
                        SELECT %s,n.id,%s,%s FROM networks n
                        WHERE n.challenge_id=%s AND n.host_device=%s""",
                     (machine, mac, address, self.instance, device))
        enrolled = self.sql("""INSERT INTO research_host_enrollment(machine_id,agent_id,registered_at)
            VALUES (%s,'017',NOW()-INTERVAL '1 minute') RETURNING registered_at""", (machine,))[0][0]
        start = self.sql("""INSERT INTO instance_activations(challenge_id,user_id,attempt_id)
            VALUES (%s,%s,%s) RETURNING activated_at""", (self.instance, self.user_id, self.grade))[0][0]
        networks = self.sql("""SELECT n.id,n.host_device FROM research_capture_sources s
            JOIN networks n ON n.id=s.source_id WHERE s.attempt_id=%s AND s.kind='packets'""",
            (self.grade,))
        self.assertEqual([device for _, device in networks], ['isolated'])
        self.assertEqual(self.sql('SELECT * FROM api.research_packet_scope(%s,%s,%s)',
                                  (self.grade, self.instance, networks[0][0])),
                         [([guest], [guest])])
        manifest, payload = host_recording(
            start, attempt_id=self.grade, instance_id=self.instance, source_id=machine,
            participants=[{'user_id': self.user_id, 'preference_revision': 1}],
        )
        with self.assertRaises(self.psycopg2.errors.InsufficientPrivilege):
            self.repo.call('research_receive_policy', self.grade, self.instance, 'host-events',
                           machine, manifest['started_at'], manifest['ended_at'])
        from psycopg2 import sql
        from heist.monitoring.research_collect import source_binding
        from heist.monitoring.research_schedule import active_networks
        from heist.monitoring.research_wazuh import source as host_scope
        with self.assertRaises(self.psycopg2.errors.InsufficientPrivilege):
            self.repo.call('research_collect_source', 'host-events', machine)
        archive = ResearchArchive(Path(self.temporary.name) / 'research', reserve=0)
        with closing(self.psycopg2.connect(**self.settings)) as worker:
            with worker, worker.cursor() as cursor:
                cursor.execute(sql.SQL('''GRANT EXECUTE ON FUNCTION
                    api.research_receive_policy(BIGINT,BIGINT,TEXT,BIGINT,TIMESTAMPTZ,TIMESTAMPTZ),
                    api.research_commit_chunk(BIGINT,BIGINT,TEXT,BIGINT,TIMESTAMPTZ,TIMESTAMPTZ,BIGINT,BIGINT,TEXT,BIGINT,BIGINT,BIGINT),
                    api.research_collect_source(TEXT,BIGINT),api.research_collect_active_networks(),
                    api.research_host_source(BIGINT,TEXT,TIMESTAMPTZ,BOOLEAN),
                    api.research_inspection_chunk(BIGINT,BIGINT,BOOLEAN,TEXT)
                    TO {}''').format(sql.Identifier(self.observer_role)))
                cursor.execute(sql.SQL('SET ROLE {}').format(sql.Identifier(self.observer_role)))
            with self.assertRaises(self.psycopg2.errors.InsufficientPrivilege), worker, worker.cursor() as cursor:
                cursor.execute('SELECT * FROM public.research_capture_identity')
            self.assertEqual(source_binding(worker, 'host-events', machine)[:4],
                             (self.grade, self.instance, self.user_id, 1))
            self.assertRaises(PermissionError, source_binding, worker, 'host-events', machine + 1)
            self.assertIn(networks[0][0], active_networks(worker))
            self.assertEqual(host_scope(worker, machine, '017', start),
                             (self.grade, self.instance, self.user_id, 1, enrolled))
            self.assertIsNone(host_scope(worker, machine, '018', start))
            self.assertIsNone(host_scope(worker, machine, '017', enrolled))

            for field, value in (('source_id', machine + 1), ('instance_id', self.instance + 1),
                                 ('participants', [{'user_id': self.admin, 'preference_revision': 1}])):
                with self.subTest(field=field), self.assertRaises(PermissionError):
                    receive(worker, archive, frame({**manifest, field: value}, payload), enabled=True)
            result = receive(worker, archive, frame(manifest, payload), enabled=True)
            self.assertEqual(result, receive(worker, archive, frame(manifest, payload), enabled=True))
            self.assertEqual(self.sql('SELECT chunk_id FROM research_chunks WHERE attempt_id=%s',
                                      (self.grade,)), [(result['chunk_id'],)])
            legacy_id = 'e' * 64
            self.sql("""INSERT INTO research_chunks
                        (attempt_id,chunk_id,kind,source_id,started_at,ended_at,records,raw_bytes)
                        VALUES (%s,%s,'packets',%s,%s,%s,1,100)""",
                     (self.grade, legacy_id, networks[0][0], manifest['started_at'], manifest['ended_at']))
            from heist.platform.management import research_delivery
            from psycopg2.extras import RealDictCursor
            with closing(self.psycopg2.connect(**self.settings)) as diagnostics:
                with diagnostics.cursor(cursor_factory=RealDictCursor) as cursor:
                    delivery = research_delivery(cursor)
                self.assertEqual(delivery['capture_status'], 'receiving')
                self.assertGreaterEqual(next(stream['reporting_sources'] for stream in delivery['streams']
                                             if stream['kind'] == 'host-events'), 1)
            from datetime import datetime, timezone
            packet_policy = next(item for item in self.repo.call('web_research_collection', self.admin)
                                 if item['kind'] == 'packets')
            host_policy = next(item for item in self.repo.call('web_research_collection', self.admin)
                               if item['kind'] == 'host-events')
            self.assertTrue(self.repo.scalar('web_set_research_collection', self.admin,
                                             'packets', False, packet_policy['revision']))
            self.assertNotIn(networks[0][0], active_networks(worker))
            self.assertIsNotNone(host_scope(worker, machine, '017', start))
            self.assertTrue(self.repo.scalar('web_set_research_collection', self.admin,
                                             'packets', True, packet_policy['revision'] + 1))
            self.assertIn(networks[0][0], active_networks(worker))
            self.assertTrue(self.repo.scalar('web_set_research_collection', self.admin,
                                             'host-events', False, host_policy['revision']))
            self.assertIsNone(host_scope(worker, machine, '017', start))
            with self.assertRaises(PermissionError):
                receive(worker, archive, frame(manifest, payload), enabled=True)
            self.assertTrue(self.repo.scalar('web_set_research_collection', self.admin,
                                             'host-events', True, host_policy['revision'] + 1))
            with self.assertRaises(PermissionError):
                receive(worker, archive, frame(manifest, payload), enabled=True)
            now = datetime.now(timezone.utc)
            self.assertIsNotNone(host_scope(worker, machine, '017', now))
            # The remainder of this fixture exercises pre-existing receipts and their original window.
            self.sql('UPDATE public.research_collection_policy SET changed_at=NULL')
            self.assertIsNone(self.repo.call('web_research_recording_overview', self.user_id,
                                             self.grade, one=True))
            query = {'actor_id': self.user_id, 'subject_id': self.grade, 'live': False,
                     'chunk': result['chunk_id'], 'offset': 0}
            with self.assertRaises(PermissionError):
                inspect(worker, archive.root, query)
            self.assertIsNone(self.repo.scalar('research_inspection_attempt', self.user_id, self.instance, True))
            self.assertEqual(self.repo.scalar('research_inspection_attempt', self.admin, self.instance, True),
                             self.grade)

            self.repo.scalar('web_manage_research_grant', self.admin, self.user_id, self.template, 'viewer', True)
            overview = self.repo.call('web_research_recording_overview', self.user_id, self.grade, one=True)
            chunks = self.repo.call('web_research_inspection_chunks', self.user_id, self.grade, False,
                                    'host-events', None)
            self.assertEqual(self.repo.call('web_research_inspection_chunks', self.user_id,
                                            self.grade, False, 'packets', None), [])
            with self.assertRaises(PermissionError):
                inspect(worker, archive.root, {**query, 'chunk': legacy_id})
            self.assertEqual([entry['chunk_id'] for entry in chunks], [result['chunk_id']])
            page = inspect(worker, archive.root, query)
            self.assertEqual(page['rows'][0]['kind'], 'command')
            self.assertFalse(page['next_offset'])
            with self.assertRaises(PermissionError):
                inspect(worker, archive.root, {**query, 'subject_id': self.grade + 123})

            self.assertEqual(overview['coverage'], 'measured')
            host, packets = overview['streams']
            self.assertEqual((host['records'], host['reporting_sources']), ('1', 1))
            self.assertEqual((packets['reporting_sources'], packets['expected_sources']), (0, 1))
            self.assertFalse(self.repo.scalar('research_export_authorized', self.user_id, self.grade))
            self.repo.scalar('web_manage_research_grant', self.admin, self.user_id,
                             self.template, 'training_operator', True)
            self.repo.scalar('web_manage_research_grant', self.admin, self.user_id,
                             self.template, 'viewer', False)
            with self.assertRaises(PermissionError):
                inspect(worker, archive.root, query)
            self.repo.scalar('web_manage_research_grant', self.admin, self.user_id,
                             self.template, 'viewer', True)
            self.assertFalse(self.repo.scalar('research_export_authorized', self.user_id, self.grade))
            self.sql("UPDATE challenges SET lifecycle_state='EXPIRED' WHERE id=%s", (self.instance,))
            self.assertIsNone(host_scope(worker, machine, '017', start))
            self.assertEqual(host_scope(worker, machine, '017', start, closed=True),
                             (self.grade, self.instance, self.user_id, 1, enrolled))
            self.sql("""UPDATE research_attempts SET started_at=started_at-INTERVAL '20 minutes',
                ended_at=started_at-INTERVAL '16 minutes' WHERE attempt_id=%s""", (self.grade,))
            self.assertTrue(self.repo.scalar('research_export_authorized', self.user_id, self.grade))
            from heist.api.public import create_app
            import io
            import json
            import subprocess
            import sys
            import tarfile
            with worker, worker.cursor() as cursor:
                cursor.execute('RESET ROLE')
                cursor.execute(sql.SQL('''GRANT EXECUTE ON FUNCTION
                    api.research_export_authorized(BIGINT,BIGINT),
                    api.research_begin_export(BIGINT,BIGINT)
                    TO {}''').format(sql.Identifier(self.observer_role)))
                cursor.execute(sql.SQL('SET ROLE {}').format(sql.Identifier(self.observer_role)))

            def archive_process(config, alias):
                self.assertEqual(alias, 'heist-research-export')
                script = """
from contextlib import closing
import json
from pathlib import Path
import os
import sys
import psycopg2
from psycopg2 import sql
from heist.monitoring.research_export import export
with closing(psycopg2.connect(**json.loads(os.environ['HEIST_TEST_EXPORT_DB']))) as db:
    with db.cursor() as cursor:
        cursor.execute(sql.SQL('SET ROLE {}').format(sql.Identifier(sys.argv[2])))
    db.commit()
    export(db, Path(sys.argv[1]), json.load(sys.stdin), sys.stdout.buffer)
"""
                return subprocess.Popen(
                    [sys.executable, '-c', script, str(archive.root), self.observer_role],
                    env={**os.environ, 'HEIST_TEST_EXPORT_DB': json.dumps(self.settings)},
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                )

            app = create_app({'TESTING': True, 'WEB_SESSION_SECRET': 'a'*64,
                              'RESEARCH_CATALOG_ENABLED': True,
                              'RESEARCH_EXPORT_SSH_CONFIG': '/fixture/ssh_config'},
                             repository_factory=lambda: database.Repository(
                                 lambda: self.psycopg2.connect(**self.api_settings)), clock=lambda: self.now)
            client = app.test_client()
            path = f'https://localhost/api/research/attempts/{self.grade}/export'
            self.assertEqual(client.head(path).status_code, 401)
            csrf = client.get('https://localhost/api/session').json['data']['csrf_token']
            logged_in = client.post('https://localhost/api/login', headers={'X-CSRF-Token': csrf},
                                    json={'username': self.username, 'password': 'legacy-password'})
            self.assertEqual(logged_in.status_code, 200, logged_in.json)
            with patch('heist.api.public.research_download.storage_command', side_effect=archive_process) as transport:
                self.assertEqual(client.head(path, headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
                transport.assert_not_called()
                self.assertEqual(client.head(path).status_code, 204)
                self.assertEqual(self.sql('SELECT actor_id FROM research_export_audit WHERE attempt_id=%s',
                                          (self.grade,)), [])
                with client.get(path, buffered=True) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.mimetype, 'application/zstd')
                    self.assertIn(f'heist-attempt-{self.grade}.tar.zst', response.headers['Content-Disposition'])
                    tar = subprocess.check_output(['zstd', '-qdc'], input=response.data)
            with tarfile.open(fileobj=io.BytesIO(tar), mode='r:') as result_tar:
                chunk = result['chunk_id']
                self.assertEqual(result_tar.extractfile(chunk + '/payload.jsonl').read(), payload)
                self.assertNotIn('participants', json.load(result_tar.extractfile(chunk + '/manifest.json')))
            self.assertEqual(self.sql('SELECT actor_id FROM research_export_audit WHERE attempt_id=%s',
                                      (self.grade,)), [(self.user_id,)])
            self.sql("""UPDATE training_preferences SET opted_out=TRUE,revision=revision+1,
                updated_at=clock_timestamp() WHERE user_id=%s""", (self.user_id,))
            with self.assertRaises(PermissionError):
                receive(worker, archive, frame(manifest, payload), enabled=True)
            self.assertFalse(self.repo.scalar('research_export_authorized', self.user_id, self.grade))
            with self.assertRaises(PermissionError):
                inspect(worker, archive.root, query)
            self.assertEqual(self.repo.call('web_research_recording_overview', self.user_id,
                                           self.grade, one=True)['streams'], [])

    def test_research_retention_preview_and_storage_confirmed_deletion(self):
        from contextlib import closing
        from heist.monitoring.research_cleanup import remove_one
        from tests.test_research_archive import ResearchArchiveTests

        library_fixture = ResearchArchiveTests()
        library_fixture.setUp()
        self.addCleanup(library_fixture.doCleanups)
        library_fixture.manifest['attempt_id'] = self.grade
        library_fixture.receive()
        self.sql("""INSERT INTO research_attempts(attempt_id,instance_id,exercise_id,exercise_name,started_at,ended_at)
                    VALUES (%s,%s,%s,'Retention fixture',NOW()-INTERVAL '10 days',NOW()-INTERVAL '9 days')""",
                 (self.grade, self.instance, self.template))
        repo = self.repo
        self.assertIsNone(repo.call('web_research_retention', self.admin, one=True)['days'])
        first = repo.call('web_research_retention_preview', self.admin, 7, one=True)
        self.assertEqual(first['affected'], 0)
        self.sql('INSERT INTO research_recordings(attempt_id) VALUES (%s)', (self.grade,))
        self.assertFalse(repo.scalar('web_apply_research_retention', self.admin, 7, first['fingerprint']))
        preview = repo.call('web_research_retention_preview', self.admin, 7, one=True)
        self.assertEqual(preview['sample'], [self.grade])
        self.assertIsNone(repo.scalar('web_request_research_deletion', self.admin, self.grade))
        repo.scalar('web_manage_research_grant', self.admin, self.user_id, self.template, 'viewer', True)
        self.assertIsNone(repo.scalar('web_request_research_deletion', self.user_id, self.grade))
        self.assertTrue(repo.scalar('web_apply_research_retention', self.admin, 7, preview['fingerprint']))
        with closing(self.psycopg2.connect(**self.settings)) as worker:
            self.assertTrue(remove_one(worker, library_fixture.archive))
            self.assertFalse(remove_one(worker, library_fixture.archive))
        state = repo.call('web_research_recording_states', self.user_id, [self.grade], one=True)
        self.assertEqual(state['state'], 'deleted')
        self.assertFalse((library_fixture.path / 'attempts' / str(self.grade)).exists())
        self.assertTrue(self.sql('SELECT id FROM completed_challenges WHERE id=%s', (self.grade,)))

    def test_explicit_research_deletion_remains_pending_when_storage_cannot_confirm(self):
        from contextlib import closing
        from heist.monitoring.research_cleanup import remove_one
        from tests.test_research_archive import ResearchArchiveTests

        archive_fixture = ResearchArchiveTests()
        archive_fixture.setUp()
        self.addCleanup(archive_fixture.doCleanups)
        archive_fixture.manifest['attempt_id'] = self.grade
        self.sql("""INSERT INTO research_attempts(attempt_id,instance_id,exercise_id,exercise_name,started_at,ended_at)
                    VALUES (%s,%s,%s,'Deletion fixture',NOW()-INTERVAL '1 hour',NOW())""",
                 (self.grade, self.instance, self.template))
        self.sql('INSERT INTO research_recordings(attempt_id) VALUES (%s)', (self.grade,))
        for permission in ('training_operator', 'delete_recording'):
            self.repo.scalar('web_manage_research_grant', self.admin, self.user_id, self.template, permission, True)
        with self.assertRaises(self.psycopg2.errors.InsufficientPrivilege):
            self.repo.scalar('research_claim_deletion')
        self.assertEqual(self.repo.scalar('web_request_research_deletion', self.user_id, self.grade), 'pending')
        with closing(self.psycopg2.connect(**self.settings)) as worker:
            with self.assertRaises(KeyError):
                remove_one(worker, archive_fixture.archive)
            state = self.repo.call('web_research_recording_states', self.user_id, [self.grade], one=True)
            self.assertEqual(state['state'], 'pending')
            self.assertFalse(state['may_delete'])
            archive_fixture.receive()
            self.assertTrue(remove_one(worker, archive_fixture.archive))
        self.assertEqual(self.repo.scalar('web_request_research_deletion', self.user_id, self.grade), 'deleted')

    def release(self,user,*,expected_challenge_id):
        changed=self.sql('UPDATE users SET running_challenge=NULL WHERE id=%s AND running_challenge=%s RETURNING id',(user,expected_challenge_id))
        if changed:self.sql("UPDATE challenges SET lifecycle_state='EXPIRED',pre_assigned_user_id=NULL WHERE id=%s",(expected_challenge_id,))
        return bool(changed)

    def test_native_operation_reconciliation_checks_role_state_and_receipt(self):
        operation='d'*32
        with self.assertRaises(RuntimeError):
            self.journal.execute('user',self.user_id,'launch_challenge',{},lambda: (_ for _ in ()).throw(RuntimeError('uncertain')),request_id=operation)
        reason='Assignment, VM and network state independently inspected'
        with self.assertRaises(AdminError):self.service.reconcile_operation(self.user_id,'user',self.user_id,operation,reason,operation)
        with self.assertRaises(AdminError):self.service.reconcile_operation(self.admin,'user',self.user_id,operation,reason,'e'*32)
        result=self.service.reconcile_operation(self.admin,'user',self.user_id,operation,reason,operation)
        self.assertEqual(result['state'],'RESOLVED')
        self.assertEqual(self.journal.inspect('user',self.user_id)['resolved_by'],self.admin)
        with self.assertRaises(AdminError):self.service.reconcile_operation(self.admin,'user',self.user_id,operation,reason,operation)

    def test_users_are_admin_only_search_is_literal_and_secrets_are_excluded(self):
        with self.assertRaises(AdminError) as rejected:self.service.users(self.user_id)
        self.assertEqual(rejected.exception.status,403)
        items=self.service.users(self.admin,self.username)['users']
        self.assertTrue(any(user['id']==self.user_id for user in items))
        self.assertNotIn('password_hash',str(items));self.assertNotIn(self.old_hash,str(items))
        self.assertEqual(self.service.users(self.admin,'%')['users'],[])
        self.sql('UPDATE users SET is_admin=FALSE WHERE id=%s',(self.admin,))
        with self.assertRaises(AdminError):self.service.instances(self.admin)

    def test_user_sorting_and_invalid_columns(self):
        names=['sort_z_'+self.username,'sort_a_'+self.username]
        for name in names:
            self.sql("SELECT id FROM api.create_user(%s,%s,%s,%s,'127.0.0.1')",
                     (name,name+'@example.invalid',self.old_hash,self.legacy_salt))
        ascending=[item['username'] for item in self.service.users(self.admin,'sort_',sort='user')['users']]
        descending=[item['username'] for item in self.service.users(self.admin,'sort_',sort='user',order='desc')['users']]
        self.assertEqual(ascending,sorted(names))
        self.assertEqual(descending,list(reversed(ascending)))
        self.assertTrue(all(item['is_admin'] for item in self.service.users(self.admin,role='admin')['users']))
        self.assertTrue(all(not item['is_admin'] for item in self.service.users(self.admin,role='student')['users']))
        with self.assertRaises(AdminError):self.service.users(self.admin,sort='username; DROP TABLE users')

    def test_instance_ordering_is_validated_before_query(self):
        self.assertEqual(self.service.instances(self.admin,search=self.username,sort='instance',order='desc')['instances'][0]['id'],self.instance)
        with self.assertRaises(AdminError):self.service.instances(self.admin,sort='id; DROP TABLE challenges')

    def test_role_changes_revoke_sessions_are_idempotent_and_cannot_change_self(self):
        result=self.service.change_user(self.admin,self.user_id,'role',self.username,administrator=True,request_id='a'*32)
        self.assertTrue(result['sessions_revoked'])
        self.assertEqual(self.sql('SELECT is_admin FROM users WHERE id=%s',(self.user_id,)),[(True,)])
        self.service.change_user(self.admin,self.user_id,'role',self.username,administrator=True,request_id='a'*32)
        self.assertEqual(self.sql('SELECT auth_version FROM web_auth_state WHERE user_id=%s',(self.user_id,)),[(1,)])
        name=self.sql('SELECT username FROM users WHERE id=%s',(self.admin,))[0][0]
        with self.assertRaises(AdminError):self.service.change_user(self.admin,self.admin,'role',name,administrator=False)
        self.assertEqual(self.sql('SELECT is_admin FROM users WHERE id=%s',(self.admin,)),[(True,)])

    def test_completed_operation_replay_still_requires_current_actor_authority(self):
        self.service.change_user(self.admin,self.user_id,'revoke_sessions',self.username,request_id='b'*32)
        self.sql('UPDATE users SET is_admin=FALSE WHERE id=%s',(self.admin,))
        with self.assertRaises(AdminError) as error:
            self.service.change_user(self.admin,self.user_id,'revoke_sessions',self.username,request_id='b'*32)
        self.assertEqual(error.exception.status,403)

    def test_password_reset_sets_required_change_and_never_journals_secrets(self):
        secret='temporary-password-for-fixture'
        self.service.change_user(self.admin,self.user_id,'password',self.username,password=secret)
        stored,salt,reset,valid=self.sql("SELECT password_hash,password_salt,password_reset,password_reset_timestamp>CURRENT_TIMESTAMP-INTERVAL '1 minute' FROM users WHERE id=%s",(self.user_id,))[0]
        self.assertTrue(verify_password(stored,secret,salt));self.assertTrue(reset);self.assertTrue(valid)
        for path in Path(self.temporary.name).rglob('*.json'):
            self.assertNotIn(secret,path.read_text());self.assertNotIn(stored,path.read_text())
        self.assertEqual(self.sql('SELECT count(*) FROM web_sessions WHERE user_id=%s',(self.user_id,)),[(0,)])

    def test_wrong_confirmation_and_invalid_action_have_no_account_effects(self):
        for args in [('role','wrong'),('shell',self.username)]:
            with self.assertRaises(AdminError):self.service.change_user(self.admin,self.user_id,*args,administrator=True)
        self.assertEqual(self.sql('SELECT is_admin,password_hash FROM users WHERE id=%s',(self.user_id,)),[(False,self.old_hash)])
        self.assertEqual(self.sql('SELECT count(*) FROM web_auth_state WHERE user_id=%s',(self.user_id,)),[(0,)])

    def test_inspection_and_release_use_exact_assignment_and_keep_grades(self):
        detail=self.service.instance(self.admin,self.instance)
        self.assertEqual(detail['user_id'],self.user_id)
        self.assertEqual(detail['state'],'ACTIVE')
        self.assertEqual(detail['monitoring']['network_coverage'],'unverified')
        self.assertEqual({m['machine_id'] for m in detail['monitoring']['machines']},{m['id'] for m in detail['machines']})
        self.service.change_instance(self.admin,self.instance,'release')
        self.stop.assert_called_once_with(self.user_id,expected_challenge_id=self.instance)
        self.assertEqual(self.sql('SELECT running_challenge FROM users WHERE id=%s',(self.user_id,)),[(None,)])
        self.teardown.assert_not_called();self.launch.assert_not_called()

    def test_reserved_provisioning_instance_displays_intended_user_without_early_assignment(self):
        self.sql('UPDATE users SET running_challenge=NULL WHERE id=%s',(self.user_id,))
        self.sql("UPDATE challenges SET lifecycle_state='PROVISIONING' WHERE id=%s",(self.instance,))
        summary=next(item for item in self.service.instances(self.admin)['instances'] if item['id']==self.instance)
        detail=self.service.instance(self.admin,self.instance)
        self.assertEqual(summary['username'],self.username)
        self.assertEqual(detail['username'],self.username)
        self.assertEqual(summary['pre_assigned_user_id'],self.user_id)
        self.assertIsNone(summary['user_id'])
        self.assertIsNone(detail['user_id'])

    def test_remove_refuses_assigned_reserved_and_provisioning_instances(self):
        with self.assertRaises(AdminError):self.service.change_instance(self.admin,self.instance,'remove')
        self.sql('UPDATE users SET running_challenge=NULL WHERE id=%s',(self.user_id,))
        self.sql("UPDATE challenges SET lifecycle_state='READY' WHERE id=%s",(self.instance,))
        with self.assertRaises(AdminError):self.service.change_instance(self.admin,self.instance,'remove')
        self.sql("UPDATE challenges SET lifecycle_state='PROVISIONING',pre_assigned_user_id=NULL WHERE id=%s",(self.instance,))
        with self.assertRaises(AdminError):self.service.change_instance(self.admin,self.instance,'remove')
        self.teardown.assert_not_called()

    def test_remove_expired_instance_accepts_its_historical_student_reservation(self):
        # stop_challenge expires and unassigns, retaining the historical owner.
        self.sql('UPDATE users SET running_challenge=NULL WHERE id=%s',(self.user_id,))
        self.sql("UPDATE challenges SET lifecycle_state='EXPIRED' WHERE id=%s",(self.instance,))
        self.service.change_instance(self.admin,self.instance,'remove')
        self.teardown.assert_called_once_with(self.instance,expected_template_id=self.template)
        self.assertEqual(self.sql('SELECT count(*) FROM challenges WHERE id=%s',(self.instance,)),[(0,)])
        self.assertEqual(self.sql('SELECT count(*) FROM completed_challenges WHERE id=%s',(self.grade,)),[(1,)])
        self.launch.assert_not_called()

    def test_failed_remove_exposes_its_instance_journal_despite_historical_owner(self):
        self.sql('UPDATE users SET running_challenge=NULL WHERE id=%s',(self.user_id,))
        self.sql("UPDATE challenges SET lifecycle_state='EXPIRED' WHERE id=%s",(self.instance,))
        self.teardown.side_effect=RuntimeError('fixture host cleanup failure')
        with self.assertRaises(RuntimeError):self.service.change_instance(self.admin,self.instance,'remove')
        operation=self.service.instance(self.admin,self.instance)['operation']
        self.assertEqual(operation['scope'],'instance')
        self.assertEqual(operation['resource'],self.instance)
        self.assertEqual(operation['state'],'NEEDS_REVIEW')
        with self.assertRaises(RecoveryRequired):self.service.change_instance(self.admin,self.instance,'remove')
        self.assertEqual(self.teardown.call_count,1)

    def test_operation_registry_retains_orphans_without_exposing_receipt_results(self):
        import json
        self.service.change_user(self.admin,self.user_id,'revoke_sessions',self.username)
        current=Path(self.temporary.name)/('user-'+str(self.user_id))/'current.json'
        value=json.loads(current.read_text());value['result']={'password':'must-stay-private'}
        current.write_text(json.dumps(value))
        orphan=Path(self.temporary.name)/'instance-999'
        orphan.mkdir(mode=0o700)
        (orphan/'current.json').write_text(json.dumps({'scope':'instance','resource':999,'id':'c'*32,'action':'admin_remove','state':'NEEDS_REVIEW','started':'2026-11-08T12:00:00Z'}))
        result=self.service.jobs(self.admin)
        self.assertEqual(len(result['jobs']),2)
        self.assertNotIn('must-stay-private',str(result))
        self.assertEqual(self.service.jobs(self.admin,state='NEEDS_REVIEW')['jobs'][0]['resource'],999)
        with self.assertRaises(AdminError):self.service.jobs(self.user_id)
        current.write_text('{')
        unavailable=self.service.jobs(self.admin,state='UNAVAILABLE')['jobs']
        self.assertEqual(len(unavailable),1)
        self.assertEqual(unavailable[0]['resource'],self.user_id)

    def test_rebuild_stops_removes_then_launches_and_keeps_the_user(self):
        self.service.change_instance(self.admin,self.instance,'rebuild')
        self.teardown.assert_called_once_with(self.instance,expected_template_id=self.template)
        self.launch.assert_called_once_with(self.template,self.user_id)
        self.assertEqual(self.sql('SELECT user_id,challenge_template_id FROM completed_challenges WHERE id=%s',(self.grade,)),[(self.user_id,self.template)])
        self.assertEqual(self.sql('SELECT count(*) FROM users WHERE id=%s',(self.user_id,)),[(1,)])
        self.assertEqual(self.sql('SELECT count(*) FROM challenges WHERE id=%s',(self.instance,)),[(0,)])

    def test_failed_rebuild_blocks_replay_and_does_not_start_another_instance(self):
        self.teardown.side_effect=RuntimeError('fixture teardown interrupted')
        with self.assertRaises(RuntimeError):self.service.change_instance(self.admin,self.instance,'rebuild')
        self.launch.assert_not_called()
        self.assertEqual(self.journal.inspect('user',self.user_id)['state'],'NEEDS_REVIEW')
        with self.assertRaises(RecoveryRequired):self.service.change_user(self.admin,self.user_id,'revoke_sessions',self.username)

    def test_internal_api_rechecks_actor_and_validates_input_without_commands(self):
        from heist.api.internal import create_app
        app=create_app({'BACKEND_AUTHENTICATION_TOKEN':'fixture-token','OPERATION_DIRECTORY':self.temporary.name,'MAINTENANCE_FILE':self.temporary.name+'/absent','CLEANUP_FILE':self.temporary.name+'/not-ready'},services={'get_db_connection':lambda:self.psycopg2.connect(**self.settings),'stop_challenge':self.stop,'teardown_challenge':self.teardown,'launch_challenge':self.launch})
        client=app.test_client();headers={'Authentication-Token':'fixture-token'}
        self.assertEqual(client.get('/admin/users',base_url='https://localhost',json={'actor_id':self.admin}).status_code,401)
        self.assertEqual(client.get('/admin/users',base_url='https://localhost',headers=headers,json={'actor_id':self.user_id}).status_code,403)
        self.assertEqual(client.get('/admin/users',base_url='https://localhost',headers=headers,json={'actor_id':self.admin}).status_code,200)
        self.assertEqual(client.post('/admin/instances/manage',base_url='https://localhost',headers=headers,json={'actor_id':self.admin,'instance_id':self.instance,'action':'rebuild'}).status_code,503)
        self.stop.assert_not_called()
        self.assertEqual(client.post('/admin/users/manage',base_url='https://localhost',headers=headers,json={'actor_id':True,'user_id':self.user_id}).status_code,400)

    def test_concurrent_cross_demotion_cannot_use_revoked_administrator_authority(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        self.sql('UPDATE users SET is_admin=TRUE WHERE id=%s',(self.user_id,))
        def initially_serializable():
            connection=self.psycopg2.connect(**self.settings)
            connection.set_session(isolation_level='SERIALIZABLE')
            return connection
        self.service.connect=initially_serializable
        barrier=threading.Barrier(2)
        def change(actor,target,name):
            barrier.wait(timeout=5)
            try:self.service.change_user(actor,target,'role',name,administrator=False);return 'changed'
            except AdminError as error:return error.status
        with ThreadPoolExecutor(max_workers=2) as workers:
            a=workers.submit(change,self.admin,self.user_id,self.username)
            b=workers.submit(change,self.user_id,self.admin,'adm_'+self.username)
            results=[a.result(timeout=10),b.result(timeout=10)]
        self.assertCountEqual(results,['changed',403])
        self.assertEqual(self.sql('SELECT count(*) FROM users WHERE id IN (%s,%s) AND is_admin',(self.admin,self.user_id)),[(1,)])

    def test_network_inspection_retains_prefixes_and_multihomed_connections(self):
        disk=self.sql("INSERT INTO disk_files(user_id,display_name,proxmox_filename) VALUES (%s,'fixture','fixture.ova') RETURNING id",(self.user_id,))[0][0]
        template=self.sql("INSERT INTO machine_templates(challenge_template_id,name,disk_file_id,cores,ram_gb) VALUES (%s,'gateway',%s,1,1) RETURNING id",(self.template,disk))[0][0]
        machine=self.sql('INSERT INTO machines(machine_template_id,challenge_id) VALUES (%s,%s) RETURNING id',(template,self.instance))[0][0]
        for name,accessible in [('entry',True),('internal',False)]:
            net_template=self.sql('INSERT INTO network_templates(challenge_template_id,name,accessible,is_dmz) VALUES (%s,%s,%s,%s) RETURNING id',(self.template,name,accessible,not accessible))[0][0]
            network=self.sql("INSERT INTO networks(network_template_id,challenge_id,subnet,host_device) VALUES (%s,%s,'10.128.1.0/28','ch-fixture') RETURNING id",(net_template,self.instance))[0][0]
            self.sql("INSERT INTO network_connections(machine_id,network_id,client_mac,client_ip) VALUES (%s,%s,'02:00:00:00:00:01','10.128.1.2')",(machine,network))
        detail=self.service.instance(self.admin,self.instance)
        self.assertEqual(len(detail['networks']),2)
        self.assertEqual({net['subnet'] for net in detail['networks']},{'10.128.1.0/28'})
        self.assertEqual(len(detail['connections']),2)
        self.assertEqual({link['machine_id'] for link in detail['connections']},{machine})
        self.assertEqual(detail['machines'][0]['status'],'running')


class VMStatusTests(unittest.TestCase):
    def test_vm_inspection_is_bounded_and_does_not_return_raw_host_output(self):
        from unittest.mock import patch
        with patch('heist.platform.administration.subprocess.run',return_value=Mock(returncode=0,stdout='status: running\n')) as run:
            self.assertEqual(Administration.vm_status(123),'running')
        self.assertEqual(run.call_args.args[0],['qm','status','123'])
        self.assertEqual(run.call_args.kwargs['timeout'],2)
        with patch('heist.platform.administration.subprocess.run',return_value=Mock(returncode=1,stdout='private diagnostic')):
            self.assertEqual(Administration.vm_status(123),'unavailable')

    def test_vm_status_timeout_is_visible_without_exposing_the_exception(self):
        import subprocess
        from unittest.mock import patch
        with patch('heist.platform.administration.subprocess.run',side_effect=subprocess.TimeoutExpired('qm',2)):
            self.assertEqual(Administration.vm_status(123),'unavailable')


class VmPowerObservationTests(unittest.TestCase):
    def test_transient_reboot_states_are_observed_until_running(self):
        service=Administration.__new__(Administration)
        service.status=Mock(side_effect=['stopped','unavailable','running'])
        clock=Mock(side_effect=[0,0,1]);pause=Mock()
        service.wait_for_vm_state(123,'running',clock=clock,pause=pause)
        self.assertEqual(service.status.call_count,3)
        self.assertEqual([call.args for call in pause.call_args_list],[(1,),(1,)])

    def test_unconfirmed_state_times_out_instead_of_claiming_success(self):
        service=Administration.__new__(Administration);service.status=Mock(return_value='stopped')
        clock=Mock(side_effect=[0,0,60]);pause=Mock()
        with self.assertRaisesRegex(RuntimeError,'VM state was not confirmed'):
            service.wait_for_vm_state(123,'running',clock=clock,pause=pause)
        pause.assert_called_once_with(1)
