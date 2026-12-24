import unittest
from unittest.mock import MagicMock

from heist.monitoring.grafana.hosts import TAG, dashboards, stage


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
        client.session.get.return_value.status_code = 200
        client.session.get.return_value.json.return_value = {'dashboard': {'tags': ['operator']}}
        with self.assertRaisesRegex(ValueError, 'unmanaged'):
            stage(client, 'prometheus-fixture')
        client.session.post.assert_not_called()
        self.assertFalse(client.session.get.call_args.kwargs['allow_redirects'])
        self.assertEqual(client.session.get.call_args.kwargs['verify'], '/ca.pem')

    def test_stage_verifies_each_dashboard_uid(self):
        client = MagicMock(origin='https://monitor.invalid', certificate=True)
        client.session.get.return_value.status_code = 404
        post = client.session.post.return_value
        post.status_code = 200
        post.json.side_effect = [{'uid': definition['uid']}
                                 for definition in dashboards('prometheus-fixture')]
        stage(client, 'prometheus-fixture')
        self.assertEqual(client.session.post.call_count, 3)
        client.session.delete.assert_not_called()
