"""Disposable PostgreSQL schema, roles and account fixtures without test cases."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import secrets
import unittest
import uuid

from heist.api.public.repository import Repository
from heist.security.sessions import Sessions

requires_postgres = unittest.skipUnless(os.environ.get('TEST_DATABASE_URL'),
                                        'Disposable PostgreSQL administrator connection required')


class DatabaseFixture:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import psycopg2
        from psycopg2 import sql
        from psycopg2.extensions import parse_dsn
        cls.psycopg2 = psycopg2
        cls.settings = parse_dsn(os.environ['TEST_DATABASE_URL'])
        cls.database = 'heist_web_test_'+uuid.uuid4().hex[:12]
        cls.role = cls.database+'_api'
        cls.observer_role = cls.database+'_observer'
        cls.password = secrets.token_hex(24)
        cls.addClassCleanup(cls.cleanup_database, dict(cls.settings))
        with closing(psycopg2.connect(**cls.settings)) as admin:
            admin.autocommit = True
            with admin.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(cls.database)))
                cursor.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD %s').format(sql.Identifier(cls.role)), (cls.password,))
                cursor.execute(sql.SQL('CREATE ROLE {}').format(sql.Identifier(cls.observer_role)))
            cls.settings['dbname'] = cls.database
            root = Path(__file__).resolve().parents[2]
            with closing(psycopg2.connect(**cls.settings)) as connection:
                connection.autocommit = True
                with connection.cursor() as cursor:
                    cursor.execute((root/'database/init.sql').read_text())
                    cursor.execute('CREATE SCHEMA api')
                    names = set()
                    for source in sorted((root/'database/functions/api').glob('*.sql')):
                        definition = source.read_text()
                        cursor.execute(definition)
                        names.update(re.findall(r'CREATE(?: OR REPLACE)? FUNCTION\s+([a-z_][a-z0-9_]*)', definition, re.I))
                    # The existing installer moves API functions to its private schema.
                    cursor.execute("SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND p.proname=ANY(%s)", (list(names),))
                    for (signature,) in cursor.fetchall():
                        signature = signature.removeprefix('public.')
                        cursor.execute('ALTER FUNCTION '+signature+' SET SCHEMA api')
                        cursor.execute('ALTER FUNCTION api.'+signature+' SECURITY DEFINER')
                    cursor.execute(sql.SQL('ALTER ROLE {} SET search_path = api, public').format(sql.Identifier(cls.role)))
                    cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA api TO {}').format(sql.Identifier(cls.role)))
                    cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA api TO {}').format(sql.Identifier(cls.observer_role)))
                    cursor.execute(sql.SQL('GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA api TO {}').format(sql.Identifier(cls.role)))
                    cursor.execute("SELECT set_config('heist.web_api_role', %s, false)", (cls.role,))
                    # init.sql already contains the exclusive instance index from migration 0001.
                    for migration in sorted((root / 'releases/migrations').glob('*.sql')):
                        if migration.name != '0001_exclusive_instances.sql':
                            cursor.execute(migration.read_text())
                    cursor.execute("INSERT INTO public.vpn_static_ips(vpn_static_ip) SELECT ('10.64.0.'||n)::inet FROM generate_series(2,250) n ON CONFLICT DO NOTHING")
            cls.api_settings = {**cls.settings, 'user': cls.role, 'password': cls.password}

    @classmethod
    def cleanup_database(cls, admin_settings):
        from psycopg2 import sql
        with closing(cls.psycopg2.connect(**admin_settings)) as admin:
            admin.autocommit = True
            with admin.cursor() as cursor:
                cursor.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(cls.database)))
                cursor.execute(sql.SQL('DROP ROLE IF EXISTS {}').format(sql.Identifier(cls.role)))
                cursor.execute(sql.SQL('DROP ROLE IF EXISTS {}').format(sql.Identifier(cls.observer_role)))

    def setUp(self):
        super().setUp()
        self.now = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)
        self.repo = Repository(lambda: self.psycopg2.connect(**self.api_settings))
        self.addCleanup(self.repo.close)
        self.sessions = Sessions(self.repo, 'a'*64, clock=lambda: self.now)
        self.username = 'web_'+uuid.uuid4().hex[:10]
        self.legacy_salt = secrets.token_hex(16)
        self.old_hash = hashlib.sha512((self.legacy_salt+'legacy-password').encode()).hexdigest()
        with closing(self.psycopg2.connect(**self.settings)) as admin:
            admin.autocommit = True
            with admin.cursor() as cursor:
                cursor.execute('SELECT id FROM api.create_user(%s,%s,%s,%s,%s)',
                               (self.username, self.username+'@example.invalid', self.old_hash, self.legacy_salt, '127.0.0.1'))
                self.user_id = cursor.fetchone()[0]


    def sql(self, statement, arguments=()):
        with closing(self.psycopg2.connect(**self.settings)) as connection:
            connection.autocommit = True
            with connection.cursor() as cursor:
                cursor.execute(statement, arguments)
                return cursor.fetchall() if cursor.description else None
