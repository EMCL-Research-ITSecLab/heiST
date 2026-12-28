import unittest
from unittest.mock import MagicMock

from heist.monitoring.grafana.hosts import DASHBOARDS, SCRAPE_JOBS, TAG, dashboards, stage, verify_queries


class HostDashboardTests(unittest.TestCase):
    def test_dashboard_panels_use_only_reviewed_prometheus_datasource(self):
        definitions = list(dashboards('prometheus-fixture'))
        self.assertEqual(len({item['uid'] for item in definitions}), 3)
        for definition in definitions:
            self.assertEqual(definition['tags'], [TAG])
            self.assertTrue(definition['panels'])
            for panel in definition['panels']:
                self.assertEqual(panel['datasource'], {'type': 'prometheus', 'uid': 'prometheus-fixture'})
                self.assertEqual(panel['targets'][0]['datasource'], panel['datasource'])
        with self.assertRaises(ValueError):
            list(dashboards('https://untrusted.invalid'))

    def test_existing_unmanaged_dashboard_is_never_overwritten(self):
        client = MagicMock(origin='https://monitor.invalid', certificate='/ca.pem')
        reply = client.session.get.return_value.__enter__.return_value
        reply.status_code = 200
        reply.json.return_value = {'dashboard': {'tags': ['operator']}}
        with self.assertRaisesRegex(ValueError, 'unmanaged'):
            stage(client, 'prometheus-fixture')
        client.session.post.assert_not_called()
        self.assertFalse(client.session.get.call_args.kwargs['allow_redirects'])
        self.assertEqual(client.session.get.call_args.kwargs['verify'], '/ca.pem')

    def test_stage_verifies_each_dashboard_uid(self):
        client = MagicMock(origin='https://monitor.invalid', certificate=True)
        client.session.get.return_value.__enter__.return_value.status_code = 404
        post = client.session.post.return_value.__enter__.return_value
        post.status_code = 200
        post.json.side_effect = [{'uid': definition['uid']}
                                 for definition in dashboards('prometheus-fixture')]
        stage(client, 'prometheus-fixture')
        self.assertEqual(client.session.post.call_count, 3)
        client.session.delete.assert_not_called()

    def test_existing_folder_and_version_are_preserved(self):
        client = MagicMock(origin='https://monitor.invalid', certificate=True)
        replies = [MagicMock() for _ in DASHBOARDS]
        for (uid, _, _), reply in zip(DASHBOARDS, replies):
            reply.__enter__.return_value.status_code = 200
            reply.__enter__.return_value.json.return_value = {
                'dashboard': {'uid': uid, 'tags': [TAG], 'id': 42, 'version': 7},
                'meta': {} if uid == DASHBOARDS[0][0] else {'folderUid': 'private-host-dashboards'},
            }
        client.session.get.side_effect = replies
        post = client.session.post.return_value.__enter__.return_value
        post.status_code = 200
        post.json.side_effect = [{'uid': uid} for uid, _, _ in DASHBOARDS]
        stage(client, 'prometheus-fixture')
        for call in client.session.post.call_args_list:
            payload = call.kwargs['json']
            self.assertFalse(payload['overwrite'])
            if payload['dashboard']['uid'] == DASHBOARDS[0][0]:
                self.assertNotIn('folderUid', payload)
            else:
                self.assertEqual(payload['folderUid'], 'private-host-dashboards')
            self.assertEqual(payload['dashboard']['version'], 7)

    def test_canary_reports_down_or_absent_jobs(self):
        client = MagicMock()
        client.get.return_value = {'status': 'success', 'data': {'resultType': 'vector', 'result': [
            {'metric': {'job': job}, 'value': [0, '0' if job == 'apache' else '1']}
            for job in SCRAPE_JOBS if job != 'postgres'
        ]}}
        with self.assertRaisesRegex(RuntimeError, 'apache, postgres'):
            verify_queries(client, 'prometheus-fixture')
        self.assertIn('/proxy/uid/prometheus-fixture/', client.get.call_args.args[0])

    def test_installer_creates_prometheus_once_and_stages_the_confirmed_uid(self):
        from unittest.mock import patch
        from heist.monitoring.grafana.configure_grafana import configure

        for exists in (False, True):
            with self.subTest(existing_source=exists):
                client = MagicMock(origin='https://monitor.invalid', certificate='/ca.pem')
                lookup = MagicMock()
                lookup.__enter__.return_value.status_code = 200 if exists else 404
                lookup.__enter__.return_value.json.return_value = {'uid': 'prometheus-fixture'}
                create = MagicMock()
                create.__enter__.return_value.status_code = 201
                create.__enter__.return_value.json.return_value = {'datasource': {'uid': 'prometheus-fixture'}}
                client.session.request.side_effect = [lookup] if exists else [lookup, create]
                client.get.return_value = {'type': 'prometheus', 'uid': 'prometheus-fixture'}

                with patch('heist.monitoring.grafana.configure_grafana.stage') as apply:
                    self.assertEqual(configure(client, 9090), 'prometheus-fixture')
                apply.assert_called_once_with(client, 'prometheus-fixture')
                client.get.assert_any_call('/api/user')
                calls = client.session.request.call_args_list
                self.assertEqual([call.args[0] for call in calls], ['GET'] if exists else ['GET', 'POST'])
                for call in calls:
                    self.assertEqual(call.kwargs['verify'], '/ca.pem')
                    self.assertFalse(call.kwargs['allow_redirects'])
                if not exists:
                    self.assertEqual(calls[-1].kwargs['json']['url'], 'http://127.0.0.1:9090')

    def test_unavailable_inventory_or_unconfirmed_save_stops_staging(self):
        for inventory_status, saved_status, saved_uid in (
            (403, None, None), (404, 403, None), (404, 200, 'unexpected'),
        ):
            client = MagicMock(origin='https://monitor.invalid', certificate=True)
            client.session.get.return_value.__enter__.return_value.status_code = inventory_status
            saved = client.session.post.return_value.__enter__.return_value
            saved.status_code = saved_status
            saved.json.return_value = {'uid': saved_uid}
            with self.subTest(inventory=inventory_status, save=saved_status), self.assertRaises(RuntimeError):
                stage(client, 'prometheus-fixture')
            self.assertEqual(client.session.post.call_count, int(inventory_status == 404))

    def test_canary_requires_vector_responses_for_all_core_metrics(self):
        client = MagicMock()
        samples = [{'metric': {'job': job}, 'value': [0, '1']} for job in SCRAPE_JOBS]
        client.get.return_value = {'status': 'success', 'data': {'resultType': 'vector', 'result': samples}}
        verify_queries(client, 'prometheus-fixture')
        self.assertEqual(client.get.call_count, 4)
        client.get.return_value['data']['resultType'] = 'matrix'
        with self.assertRaisesRegex(RuntimeError, 'Prometheus samples'):
            verify_queries(client, 'prometheus-fixture')

    def test_cli_renders_validates_stages_and_verifies_without_network_in_unit_tests(self):
        from contextlib import redirect_stderr, redirect_stdout
        import io
        import json
        from unittest.mock import patch

        from heist.monitoring.grafana import hosts

        base = ['--datasource-uid', 'fixture']
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(hosts.main(base), 0)
        self.assertEqual({value['uid'] for value in json.loads(stdout.getvalue())},
                         {uid for uid, _, _ in DASHBOARDS})
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as missing:
            hosts.main([*base, '--apply'])
        self.assertEqual(missing.exception.code, 2)

        client = MagicMock()
        client.get.return_value = {'type': 'prometheus', 'uid': 'fixture'}
        with (
            patch('dotenv.dotenv_values', return_value={'GRAFANA_USER': 'fixture'}),
            patch('heist.monitoring.pipeline.HTTPS', return_value=client),
            patch.object(hosts, 'stage') as apply,
            patch.object(hosts, 'verify_queries') as verify,
        ):
            self.assertEqual(hosts.main([*base, '--environment', 'fixture.env', '--verify']), 0)
            apply.assert_not_called()
            verify.assert_called_once_with(client, 'fixture')
            verify.reset_mock()
            self.assertEqual(hosts.main([*base, '--environment', 'fixture.env', '--apply']), 0)
            verify.assert_not_called()
            apply.assert_called_once_with(client, 'fixture')
            client.get.return_value = {'type': 'fake', 'uid': 'fixture'}
            with self.assertRaisesRegex(ValueError, 'Prometheus datasource'):
                hosts.main([*base, '--environment', 'fixture.env', '--apply'])
            self.assertEqual(client.close.call_count, 3)

    def test_module_entrypoint_can_render_to_stdout(self):
        import json
        import subprocess
        import sys

        raw = subprocess.check_output(
            [sys.executable, '-m', 'heist.monitoring.grafana.hosts', '--datasource-uid', 'fixture'], timeout=10,
        )
        self.assertEqual([item['uid'] for item in json.loads(raw)], [uid for uid, _, _ in DASHBOARDS])
