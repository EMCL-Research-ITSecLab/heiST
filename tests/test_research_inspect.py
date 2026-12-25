"""Bounded browser inspection over a closed packet capture."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from heist.monitoring.research_inspect import event_rows, packet_filter, packet_rows, validate_request


class ResearchInspectionTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('tshark') and shutil.which('text2pcap'), 'Wireshark CLI required')
    def test_packet_page_displays_metadata_and_uses_absolute_frame_numbers(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            text = directory / 'capture.txt'
            capture = directory / 'fixture.pcapng'
            text.write_text('0000  48 45 49 53 54 20 46 49 58 54 55 52 45 0a\n\n' * 105)
            subprocess.run(['text2pcap', '-q', '-u', '50622,50623', str(text), str(capture)],
                           check=True, capture_output=True)
            page = packet_rows(capture, 0)
            self.assertEqual(len(page), 100)
            self.assertEqual(page[0]['source'], '10.1.1.1')
            self.assertEqual(page[0]['destination_port'], '50623')
            self.assertIn('udp', page[0]['layers'])
            self.assertNotIn('HEIST', str(page))
            self.assertEqual([frame['number'] for frame in packet_rows(capture, 100)], list(range(101, 106)))
            udp = packet_filter({'address': '10.1.1.1', 'port': '50623', 'protocol': 'udp'})
            self.assertEqual(len(packet_rows(capture, 0, udp)), 101)
            self.assertEqual(packet_rows(capture, 0, packet_filter({'port': '22'})), [])
            with self.assertRaises(ValueError):
                packet_filter({'address': '10.1.1.1 || tcp'})


    def test_host_records_keep_commands_as_text_and_skip_unlisted_fields(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'host.jsonl'
            path.write_text('{"at":"first","kind":"command","command":"<script>","private":123}\n'
                            '{"at":"second","kind":"process","summary":"ok"}\n')
            self.assertEqual(event_rows(path, 0)[0],
                             {'at': 'first', 'kind': 'command', 'command': '<script>', 'number': 1})
            self.assertEqual(event_rows(path, 1), [{'at': 'second', 'kind': 'process',
                                                    'summary': 'ok', 'number': 2}])

    def test_request_cannot_supply_a_path_or_decoder_expression(self):
        request = {'actor_id': 1, 'subject_id': 2, 'live': False, 'chunk': 'a' * 64, 'offset': 0}
        self.assertEqual(validate_request(request), (1, 2, False, 'a' * 64, 0, []))
        for field, value in (('chunk', '../payload'), ('offset', '0 or tcp'), ('offset', -1), ('live', 1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_request({**request, field: value})
