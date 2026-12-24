from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from heist.monitoring import research_wazuh


NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
ENROLLMENT = NOW - timedelta(minutes=3)
SCOPE = (10, 11, 12, 1, ENROLLMENT)


def alert(groups, data=None, *, identity='017', machine='Agent_301', at=NOW):
    return json.dumps({
        'timestamp': at.isoformat(),
        'agent': {'id': identity, 'name': machine},
        'rule': {'groups': groups, 'description': 'fixture event'},
        'data': data or {},
        'full_log': 'fixture unprojected content',
    }).encode()


class ResearchHostTests(unittest.TestCase):
    def test_manager_fields_are_projected_and_host_coverage_is_explicit(self):
        for groups, data, kind in (
            (['command_executed'], {'cmd_line': 'true', 'agent': {'id': '234'}}, 'command'),
            (['process_creation'], {'win': {'eventdata': {'commandLine': 'fixture.exe'}}}, 'process'),
            (['authentication_failed'], {'password': 'fixture secret'}, 'authentication'),
            (['script_block'], {'win': {'eventdata': {'scriptBlockText': 'Get-Date'}}}, 'powershell'),
        ):
            with self.subTest(kind=kind):
                machine, identifier, _, event = research_wazuh.activity(alert(groups, data))
                self.assertEqual((machine, identifier, event['kind']), (301, '017', kind))
                self.assertNotIn('full_log', event)
                self.assertNotIn('password', event)
                self.assertEqual('command' in event, kind != 'authentication')
        self.assertIsNone(research_wazuh.activity(alert(['service_start'])))
        self.assertIsNone(research_wazuh.activity(alert(['command_executed'], machine='platform-host')))

    def test_rejects_replaced_agent_and_optout_before_publishing(self):
        batches = {}
        registration = Mock(return_value=('017', ENROLLMENT + timedelta(seconds=1)))
        raw = alert(['command_executed'], {'cmd_line': 'true'})
        with patch.object(research_wazuh, 'source', return_value=SCOPE) as scope:
            research_wazuh.offer(batches, None, registration, raw, NOW)
            self.assertEqual(batches, {})
            registration.return_value = ('017', ENROLLMENT)
            research_wazuh.offer(batches, None, registration, raw, NOW)
            self.assertEqual(len(batches), 1)
            scope.return_value = None
            with patch.object(research_wazuh, 'publish_chunk') as publish:
                research_wazuh.flush(batches, None, None, None)
                publish.assert_not_called()
            self.assertEqual(batches, {})

    def test_flush_writes_a_bounded_private_normalized_chunk(self):
        batches = {}
        with TemporaryDirectory() as temporary, patch.object(research_wazuh, 'source', return_value=SCOPE):
            raw = alert(['script_block'], {'win': {'eventdata': {'scriptBlockText': 'Get-Date'}}})
            research_wazuh.offer(batches, None, lambda _: ('017', ENROLLMENT), raw, NOW)

            def verify(root, path, config, kind, machine, scope, start, end, count):
                self.assertEqual((kind, machine, scope, count), ('host-events', 301, SCOPE, 1))
                self.assertLess(start, end)
                self.assertEqual(path.parent, root)
                self.assertEqual(json.loads(path.read_bytes())['command'], 'Get-Date')

            with patch.object(research_wazuh, 'publish_chunk', side_effect=verify) as publish:
                research_wazuh.flush(batches, None, Path(temporary), None)
                publish.assert_called_once()
            self.assertEqual(list(Path(temporary).iterdir()), [])
