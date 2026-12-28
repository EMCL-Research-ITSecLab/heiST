"""Bounded browser inspection over a closed packet capture."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, Mock, patch

from heist.monitoring import research_inspect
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


class ArchivedInspectionTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.database = MagicMock()
        self.cursor = self.database.cursor.return_value.__enter__.return_value
        self.request = {'actor_id': 7, 'subject_id': 91, 'live': False, 'offset': 0}

    def store(self, *, kind='host-events', count=1, claimed_count=None, metadata=None):
        data = b'{"kind":"process","summary":"fixture"}\n' * count
        index_count = count if claimed_count is None else claimed_count
        header = {'kind': kind, 'bytes': len(data), 'records': index_count, 'sha256': sha256(data).hexdigest()}
        raw = json.dumps(header | (metadata or {}), sort_keys=True).encode()
        key = sha256(raw).hexdigest()
        self.request['chunk'] = key
        path = self.root / 'attempts' / '91' / key
        path.mkdir(parents=True, exist_ok=True)
        (path / 'manifest.json').write_bytes(raw + b'\n')
        extension = research_inspect.KINDS[kind]
        compressed = subprocess.check_output(['zstd', '-qc'], input=data)
        (path / f'payload.{extension}.zst').write_bytes(compressed)
        self.cursor.fetchone.return_value = (91, kind, len(data), index_count)
        return path

    def inspect(self):
        return research_inspect.inspect(self.database, self.root, self.request, scratch=self.root)

    def test_paged_host_recording_uses_absolute_record_numbers_and_rechecks_authorization(self):
        self.store(count=103)
        first = self.inspect()
        self.assertEqual(len(first['rows']), 100)
        self.assertEqual(first['next_offset'], 100)
        self.request['offset'] = first['next_offset']
        second = self.inspect()
        self.assertEqual([row['number'] for row in second['rows']], [101, 102, 103])
        self.assertIsNone(second['next_offset'])
        self.request['offset'] = 103
        self.assertEqual(self.inspect(), {'kind': 'host-events', 'rows': [], 'next_offset': None})
        self.request['offset'] = 0
        # Use the verified index from the archive so this fails only on reauthorization.
        original = self.cursor.fetchone.return_value
        self.cursor.fetchone.side_effect = [original, None]
        with self.assertRaises(PermissionError):
            self.inspect()

    def test_filtered_packets_use_the_last_visible_record_as_the_cursor(self):
        self.store(kind='packets', count=250)
        self.request['filter'] = {'address': '2001:db8::1', 'protocol': 'udp'}
        rows = [{'number': index * 2} for index in range(1, 102)]
        with patch.object(research_inspect, 'packet_rows', side_effect=[rows, rows[:5]]) as packets:
            first = self.inspect()
            self.assertEqual(len(first['rows']), 100)
            self.assertEqual(first['next_offset'], 200)
            self.request['offset'] = first['next_offset']
            self.assertIsNone(self.inspect()['next_offset'])
        self.assertEqual(packets.call_args.args[1:], (200, ['udp', 'ipv6.addr == 2001:db8::1']))

    def test_receipt_identity_integrity_and_decoded_count_are_checked_before_returning_records(self):
        directory = self.store()
        header = directory / 'manifest.json'
        original = header.read_bytes()
        header.write_bytes(b'changed\n')
        with self.assertRaisesRegex(ValueError, 'Invalid archived manifest'):
            self.inspect()
        header.write_bytes(original)
        artifact = directory / 'payload.jsonl.zst'
        previous = artifact.read_bytes()
        with artifact.open('ab') as stream:
            stream.truncate(1024**2)
        with self.assertRaisesRegex(ValueError, 'compressed recording size'):
            self.inspect()
        artifact.write_bytes(previous)
        self.store(metadata={'records': 2})
        with self.assertRaisesRegex(ValueError, 'verified index'):
            self.inspect()
        self.store(metadata={'sha256': 'unknown'})
        with self.assertRaisesRegex(ValueError, 'checksum differs'):
            self.inspect()
        self.store(claimed_count=2)
        with self.assertRaisesRegex(ValueError, 'row count differs'):
            self.inspect()
        self.cursor.fetchone.return_value = None
        with self.assertRaises(PermissionError):
            self.inspect()

    def test_filters_and_archive_format_are_validated_without_returning_private_data(self):
        for filters in (None, {'other': 'x'}, {'protocol': 'unknown'},
                        {'address': 1}, {'address': 'fe80::1%guest'}, {'port': 1}, {'port': '65536'}):
            with self.subTest(filters=filters), self.assertRaises(ValueError):
                packet_filter(filters)
        self.store()
        self.request['filter'] = {'protocol': 'udp'}
        with self.assertRaisesRegex(ValueError, 'Invalid recording index'):
            self.inspect()
        with self.assertRaisesRegex(ValueError, 'Invalid inspection request'):
            validate_request(self.request | {'path': 'unexpected'})
        payload = self.root / 'bad-host.jsonl'
        payload.write_bytes(b'partial')
        with self.assertRaisesRegex(ValueError, 'Invalid stored host record'):
            event_rows(payload, 0)
        with self.assertRaisesRegex(ValueError, 'Unexpected packet fields'):
            research_inspect._packet(['incomplete'])

    def test_packet_decoder_rejects_truncated_rows_and_nonzero_exit(self):
        for output, code, error in ((b'partial', 0, 'fields exceeded'), (b'', 1, 'decoding failed')):
            with self.subTest(error=error):
                decoder = MagicMock()
                decoder.__enter__.return_value = decoder
                decoder.stdout = io.BytesIO(output)
                decoder.wait.return_value = code
                decoder.poll.return_value = None if output else code
                with (
                    patch.object(research_inspect.subprocess, 'Popen', return_value=decoder),
                    self.assertRaisesRegex(ValueError, error),
                ):
                    packet_rows(self.root / 'fixture.pcapng', 0)
                self.assertEqual(decoder.kill.call_count, int(bool(output)))

    def test_inspection_cli_validates_the_frame_and_bounds_its_reply(self):
        argv = ['--environment', 'worker.env', '--directory', str(self.root),
                '--scratch', str(self.root / 'scratch')]
        for enabled, body, result, error, maximum in (
            ('1', b'{}\n', {'rows': []}, None, 1024),
            ('1', b'{}', None, 'Research inspection unavailable', 1024),
            ('1', b' ' * 2049 + b'\n', None, 'Research inspection unavailable', 1024),
            ('1', b'{}\n', {'rows': []}, 'Research inspection unavailable', 2),
            ('0', b'{}\n', None, None, 1024),
        ):
            with self.subTest(enabled=enabled, size=len(body), maximum=maximum):
                stdout = io.StringIO()
                stdout.buffer = io.BytesIO()
                with (
                    patch.object(research_inspect, 'configuration', return_value={'HEIST_RESEARCH_INSPECT_ENABLED': enabled}),
                    patch.object(research_inspect, 'connect', return_value=self.database),
                    patch.object(research_inspect, 'signal') as signal,
                    patch.object(research_inspect, 'inspect', return_value=result),
                    patch.object(research_inspect, 'RESPONSE_BYTES', maximum),
                    patch.object(sys, 'stdin', Mock(buffer=io.BytesIO(body))),
                    redirect_stdout(stdout),
                    redirect_stderr(io.StringIO()) as stderr,
                ):
                    self.assertEqual(research_inspect.main(argv), int(bool(error)))
                signal.alarm.assert_called_with(0)
                if enabled == '0':
                    self.assertEqual(json.loads(stdout.getvalue()), {'denied': True})
                elif error:
                    self.assertEqual(stderr.getvalue().strip(), error)
                else:
                    self.assertEqual(json.loads(stdout.buffer.getvalue()), result)

    def test_module_requires_explicit_storage_paths(self):
        result = subprocess.run([sys.executable, '-m', 'heist.monitoring.research_inspect'],
                                capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout), (2, b''))
        self.assertIn(b'--directory', result.stderr)
