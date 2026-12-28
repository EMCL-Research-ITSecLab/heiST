"""Exercise the CLI against recorded Grafana response shapes without an instance."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

import requests

from heist.monitoring.grafana import grafana_updater as updater


CONFIG = Path(updater.__file__).parent / 'config'
CURRENT = {'dashboard': {'id': 42, 'uid': 'existing', 'version': 7}, 'meta': {'folderUid': 'restricted'}}
HEALTH = {'database': 'ok'}
INVENTORY = [{'uid': 'existing', 'title': 'System Monitoring', 'folderTitle': 'Restricted'}]


def reply(value, status=200):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(value).encode()
    return response


class GrafanaUpdaterTests(unittest.TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.__enter__.return_value = self.session
        self.session.post.return_value = reply({'uid': 'existing', 'status': 'success'})
        self.open_session = self.enterContext(patch.object(updater, 'get_session', return_value=self.session))
        self.enterContext(patch.object(updater, 'CONFIG', CONFIG))
        self.output = StringIO()
        self.errors = StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.errors))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_wazuh_update_preserves_folder_and_uses_optimistic_version(self):
        self.session.get.side_effect = [
            reply(HEALTH), reply({'uid': 'indexer'}), reply(INVENTORY), reply(CURRENT)
        ]
        self.assertEqual(updater.main(['--wazuh', '--debug']), 0)
        payload = self.session.post.call_args.kwargs['json']
        self.assertEqual(payload['folderUid'], 'restricted')
        self.assertFalse(payload['overwrite'])
        self.assertEqual({key: payload['dashboard'][key] for key in CURRENT['dashboard']}, CURRENT['dashboard'])
        body = json.dumps(payload)
        self.assertNotIn('$DS_WAZUH-2', body)
        self.assertNotIn('${DS_WAZUH-2}', body)
        self.assertIn('indexer', body)
        self.assertIn('Using data source UID indexer', self.output.getvalue())
        self.session.__exit__.assert_called_once()

    def test_repair_uses_the_uid_returned_by_the_datasource_write(self):
        self.session.get.side_effect = [reply(HEALTH), reply(INVENTORY), reply(CURRENT)]
        with patch('heist.monitoring.grafana.datasources.update_wazuh', return_value='repaired') as repair:
            self.assertEqual(updater.main(['--repair-wazuh-source']), 0)
        repair.assert_called_once_with(self.session, updater.GRAFANA_URL, os.environ)
        self.assertIn('"uid": "repaired"', json.dumps(self.session.post.call_args.kwargs['json']))
        for failure in (OSError('secret'), RuntimeError('secret'), KeyError('secret')):
            with self.subTest(failure=type(failure)):
                self.session.get.side_effect = [reply(HEALTH)]
                with patch('heist.monitoring.grafana.datasources.update_wazuh', side_effect=failure):
                    self.assertEqual(updater.main(['--repair-wazuh-source']), 1)
        self.assertIn('recovery backup', self.errors.getvalue())
        self.assertNotIn('secret', self.errors.getvalue())

    def test_systemd_uses_explicit_datasource_and_creates_without_template_identity(self):
        self.session.get.side_effect = [reply(HEALTH), reply([])]
        self.session.post.return_value = reply({'uid': 'created', 'status': 'success'}, 201)
        self.assertEqual(updater.main(['--systemd', '--datasource-uid', 'prometheus']), 0)
        payload = self.session.post.call_args.kwargs['json']
        self.assertNotIn('version', payload['dashboard'])
        self.assertNotIn('uid', payload['dashboard'])
        self.assertNotIn('id', payload['dashboard'])
        self.assertIn('"uid": "prometheus"', json.dumps(payload))
        self.assertNotIn('folderUid', payload)

    def test_clickhouse_updates_all_four_and_stops_on_a_grafana_conflict(self):
        responses = [reply(HEALTH), reply({'uid': 'db'})] + [reply([])] * 4
        self.session.get.side_effect = responses
        self.session.post.side_effect = [reply({'uid': f'dashboard-{i}', 'status': 'success'}, 201) for i in range(4)]
        self.assertEqual(updater.main(['--clickhouse']), 0)
        self.assertEqual(self.session.post.call_count, 4)
        titles = [item.kwargs['json']['dashboard']['title'] for item in self.session.post.call_args_list]
        self.assertEqual(len(set(titles)), 4)
        self.session.post.reset_mock()
        self.session.get.side_effect = responses
        self.session.post.side_effect = [reply({'uid': 'new', 'status': 'success'}), reply({'secret': 'private'}, 412)]
        self.assertEqual(updater.main(['--clickhouse']), 1)
        self.assertEqual(self.session.post.call_count, 2)
        self.assertIn('HTTP 412', self.errors.getvalue())
        self.assertNotIn('private', self.errors.getvalue())

    def test_clickhouse_validates_all_templates_and_targets_before_posting(self):
        self.session.get.side_effect = [reply(HEALTH)]
        for template in updater.CLICKHOUSE_FILES[:-1]:
            (self.root / template).write_text('{"title": "fixture"}')
        with patch.object(updater, 'CONFIG', self.root):
            self.assertEqual(updater.main(['--clickhouse', '--datasource-uid', 'db']), 1)
        self.session.post.assert_not_called()

    def test_custom_export_can_resolve_by_uid_or_exact_casefolded_title(self):
        file = self.root / 'dashboard.json'
        file.write_text('{"dashboard":{"title":"replacement","uid":"foreign","version":1,"panels":[{"uid":"placeholder"}]}}')
        for selector, probes in (
            ('existing', [reply(CURRENT)]),
            ('System MONITORING', [reply(INVENTORY), reply(CURRENT)]),
            ('missing', [reply({}, 404), reply([])]),
        ):
            with self.subTest(selector=selector):
                self.session.get.side_effect = [reply(HEALTH), *probes]
                self.assertEqual(updater.main([
                    '--dashboard', selector, '--file', str(file), '--datasource-uid', 'source',
                    '--datasource-placeholder', 'placeholder',
                ]), 0)
                data = self.session.post.call_args.kwargs['json']['dashboard']
                self.assertEqual(data['panels'], [{'uid': 'source'}])
                self.assertNotEqual(data.get('uid'), 'foreign')

    def test_lookup_failures_dont_become_creates(self):
        file = self.root / 'dashboard.json'
        file.write_text('{"title":"replacement"}')
        matching = [{'uid': 'existing', 'title': 'Existing'}]
        for probes, error in (
            ([reply({}, 403)], 'HTTP 403'),
            ([reply({}, 404), reply(matching + matching)], 'Several dashboards'),
            ([reply({}, 404), reply(matching), reply({}, 404)], 'disappeared'),
            ([reply({'dashboard': []})], 'invalid dashboard'),
            ([reply({'dashboard': {'uid': 'different', 'id': 42, 'version': 7}})], 'invalid dashboard identity'),
        ):
            with self.subTest(error=error):
                self.session.get.side_effect = [reply(HEALTH), *probes]
                self.assertEqual(updater.main(['--dashboard', 'Existing', '--file', str(file)]), 1)
                self.assertIn(error, self.errors.getvalue())
        self.session.post.assert_not_called()

    def test_failed_inventory_or_health_checks_return_error_without_changes(self):
        invalid_json = reply(None)
        invalid_json._content = b'nonsense fixture-secret'
        for status, action, error in (
            ([reply(HEALTH, 302)], '--list', 'HTTP 302'),
            ([reply({'database': 'unavailable'})], '--list', 'health check failed'),
            ([reply(HEALTH), invalid_json], '--list', 'invalid JSON'),
            ([reply(HEALTH), reply([{'uid': 'valid'}])], '--list', 'invalid dashboard inventory'),
            ([reply(HEALTH), reply({})], '--list-datasources', 'invalid data-source inventory'),
            ([reply(HEALTH), reply({}, 404)], '--systemd', 'Prometheus is missing'),
            ([reply(HEALTH), reply({'uid': '../path'})], '--systemd', 'no valid UID'),
        ):
            with self.subTest(error=error):
                self.session.get.side_effect = status
                self.assertEqual(updater.main([action]), 1)
                self.assertIn(error, self.errors.getvalue())
        self.assertNotIn('fixture-secret', self.errors.getvalue())
        self.session.post.assert_not_called()

    def test_success_response_requires_the_expected_uid(self):
        self.session.get.side_effect = [reply(HEALTH), reply(INVENTORY), reply(CURRENT)]
        self.session.post.return_value = reply({'status': 'success', 'uid': 'foreign'})
        self.assertEqual(updater.main(['--wazuh', '--datasource-uid', 'source']), 1)
        self.assertIn('did not confirm', self.errors.getvalue())

    def test_legacy_folder_id_is_preserved(self):
        existing = {**CURRENT, 'meta': {'folderId': 12}}
        updater.save_dashboard(self.session, {'title': 'update'}, existing)
        self.assertEqual(self.session.post.call_args.kwargs['json']['folderId'], 12)

    def test_existing_dashboard_in_general_folder_stays_there(self):
        updater.save_dashboard(self.session, {'title': 'update'}, {**CURRENT, 'meta': {}})
        payload = self.session.post.call_args.kwargs['json']
        self.assertNotIn('folderId', payload)
        self.assertNotIn('folderUid', payload)

    def test_module_cli_exits_on_missing_file_without_a_connection(self):
        result = subprocess.run([sys.executable, '-m', updater.__name__, '--dashboard', 'missing'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('--dashboard and --file must be used together', result.stderr)

    def test_list_prints_inventory_and_rejects_bad_cli_arguments_before_http(self):
        self.session.get.side_effect = [reply(HEALTH), reply(INVENTORY), reply(HEALTH),
                                        reply([{'name': 'Prometheus', 'type': 'prometheus', 'uid': 'prom'}])]
        self.assertEqual(updater.main(['--list']), 0)
        self.assertEqual(updater.main(['--list-datasources']), 0)
        self.assertIn('folder Restricted', self.output.getvalue())
        self.assertIn('UID prom', self.output.getvalue())
        self.open_session.reset_mock()
        self.assertEqual(updater.main([]), 0)
        for args in (['--dashboard', 'name'], ['--systemd', '--datasource-uid', '../invalid'],
                     ['--list', '--datasource-placeholder', 'VAR'], ['--list', '--systemd']):
            with self.subTest(args=args), self.assertRaises(SystemExit) as failure:
                updater.main(args)
            self.assertEqual(failure.exception.code, 2)
        self.open_session.assert_not_called()

    def test_invalid_export_and_http_errors_omit_data_from_logs(self):
        file = self.root / 'dashboard.json'
        for content in ('{"password": "fixture-secret",}', '["fixture-secret"]'):
            with self.subTest(content=content):
                file.write_text(content)
                self.session.get.side_effect = [reply(HEALTH)]
                self.assertEqual(updater.main(['--dashboard', 'name', '--file', str(file)]), 1)
        self.session.get.side_effect = requests.ConnectionError('fixture-secret')
        self.assertEqual(updater.main(['--list']), 1)
        self.assertNotIn('fixture-secret', self.errors.getvalue())

    def test_interactive_paths_share_the_update_and_inventory_functions(self):
        file = self.root / 'export.json'
        for choice, target, args in (
            ('1', 'update_templates', (updater.CLICKHOUSE_FILES, 'ClickHouse', 'DS_CLICKHOUSE')),
            ('2', 'update_templates', ((updater.WAZUH_FILE,), 'Wazuh-2', 'DS_WAZUH-2')),
            ('3', 'update_templates', ((updater.SYSTEMD_FILE,), 'Prometheus', 'DS_PROMETHEUS')),
            ('4', 'update_specific', ('existing', str(file))),
            ('5', 'list_datasources', ()),
        ):
            with (
                self.subTest(choice=choice),
                patch('builtins.input', side_effect=[choice, '1', str(file)]),
                patch.object(updater, target) as action,
            ):
                self.session.get.side_effect = [reply(HEALTH), reply(INVENTORY)]
                self.assertEqual(updater.main(['--interactive']), 0)
                options = {'debug': False} if target == 'update_templates' else {}
                action.assert_called_once_with(self.session, *args, **options)
        for answers, status in ((['6'], 0), (['7'], 1), (['4', 'abc'], 1), (['4', '2'], 1)):
            with self.subTest(answers=answers), patch('builtins.input', side_effect=answers):
                self.session.get.side_effect = [reply(HEALTH), reply(INVENTORY)]
                self.assertEqual(updater.main(['--interactive']), status)


class GrafanaSessionTests(unittest.TestCase):
    def test_missing_credentials_stop_before_contact_and_pinned_session_is_scoped(self):
        with patch.object(updater, 'ADMIN_PASS', None), self.assertRaisesRegex(updater.UpdateError, 'Configure Grafana'):
            updater.get_session()
        adapter = Mock()
        with (
            patch.multiple(updater, ADMIN_USER='fixture', ADMIN_PASS='private'),
            patch.dict(os.environ, {'GRAFANA_PINNED_CERTIFICATE_FILE': '/certs/pinned.pem'}),
            patch.object(updater, 'PinnedCertificateAdapter', return_value=adapter) as pinned,
            updater.get_session() as session,
        ):
            pinned.assert_called_once_with('/certs/pinned.pem')
            self.assertIs(session.get_adapter(updater.GRAFANA_URL + '/api/health'), adapter)
            self.assertEqual(session.verify, '/certs/pinned.pem')
            self.assertFalse(session.trust_env)
