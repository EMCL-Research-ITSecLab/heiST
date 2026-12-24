import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from heist.monitoring.research_collect import host_events, tap_bindings
from heist.monitoring.research_schedule import schedule


class ResearchCollectionTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bridge = self.root / 'vrt0000001'
        (self.bridge / 'brif').mkdir(parents=True)
        (self.bridge / 'ifindex').write_text('2')

    def port(self, name, index):
        port = self.root / name
        port.mkdir()
        (port / 'tun_flags').write_text('0x1002')
        (port / 'ifindex').write_text(str(index))
        (port / 'master').symlink_to(self.bridge)
        (self.bridge / 'brif' / name).symlink_to(port)

    def test_isolated_bridge_requires_all_and_only_assigned_guest_taps(self):
        self.port('tap321i1', 17)
        self.port('tap322i0', 18)
        self.assertEqual(tap_bindings(self.bridge.name, [322, 321], interfaces=self.root),
                         (2, (('tap321i1', 17), ('tap322i0', 18))))
        with self.assertRaises(PermissionError):
            tap_bindings(self.bridge.name, [321], interfaces=self.root)
        self.port('eth0', 5)
        with self.assertRaises(PermissionError):
            tap_bindings(self.bridge.name, [321, 322], interfaces=self.root)

    def test_host_input_checks_policy_and_preserves_complete_records(self):
        reader, writer = os.pipe()
        with os.fdopen(writer, 'wb') as source:
            source.write(b'{"kind":"process"}\n{"kind":"command"}\n')
        checks = []
        output = self.root / 'events.jsonl'
        with os.fdopen(reader, 'rb') as feed:
            self.assertEqual(host_events(output, lambda: checks.append(True), feed, time.monotonic()+2), 2)
        self.assertGreaterEqual(len(checks), 2)
        self.assertEqual(output.read_bytes(), b'{"kind":"process"}\n{"kind":"command"}\n')

    def test_scheduler_caps_concurrency_and_stops_every_worker_on_policy_failure(self):
        discover = Mock(side_effect=[[4, 6, 8], [4, 6, 8], ConnectionError('Policy unavailable')])
        jobs = {source: Mock(**{'poll.return_value': None}) for source in (4, 6, 8)}
        start = Mock(side_effect=jobs.get)
        with patch('heist.monitoring.research_schedule.time.sleep'), self.assertRaises(ConnectionError):
            schedule(discover, start, lambda: False, workers=2)
        self.assertEqual([call.args[0] for call in start.call_args_list], [4, 6])
        jobs[4].terminate.assert_called_once()
        jobs[6].terminate.assert_called_once()
        jobs[8].terminate.assert_not_called()
