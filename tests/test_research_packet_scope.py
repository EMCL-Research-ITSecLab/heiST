"""Research capture keeps only assigned guest endpoints."""
import ipaddress
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from heist.monitoring.research_packet_scope import capture_filter, verify_internal_packets


@unittest.skipUnless(all(shutil.which(tool) for tool in ('text2pcap', 'tcpdump', 'tshark')),
                     'Wireshark and tcpdump tools required for capture filter fixtures')
class ResearchPacketScopeTests(unittest.TestCase):
    def test_collector_and_archive_enforce_both_guest_endpoints(self):
        local = frozenset(map(ipaddress.ip_address, ('10.128.1.2', '10.128.1.3', 'fd00:1::2')))
        lab = local | frozenset(map(ipaddress.ip_address, ('10.128.2.2', 'fd00:2::2')))
        scope = local, lab
        cases = [
            ('10.128.1.2', '10.128.1.3', True),
            ('10.128.1.2', '10.128.2.2', True),
            ('10.128.2.2', '10.128.1.2', True),
            ('10.64.0.25', '10.128.1.2', False),
            ('10.128.1.2', '10.64.0.25', False),
            ('10.128.1.2', '10.128.1.1', False),
            ('10.128.1.2', '10.128.3.2', False),
            ('10.128.2.2', '10.128.2.2', False),
            ('fd00:1::2', 'fd00:2::2', True),
            ('fd00:1::2', 'fd00:8::9', False),
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            hexdump = root / 'fixture.hex'
            hexdump.write_text('0000  00 01 02 03 04 05 06 07 08 09 0a 0b\n')
            for source, destination, allowed in cases:
                with self.subTest(source=source, destination=destination):
                    capture = root / 'full.pcapng'
                    filtered = root / 'filtered.pcap'
                    version = '-6' if ':' in source else '-4'
                    subprocess.run(
                        ['text2pcap', '-q', version, f'{source},{destination}', '-u', '1024,1025',
                         str(hexdump), str(capture)],
                        capture_output=True, check=True, timeout=5,
                    )
                    subprocess.run(
                        ['tcpdump', '-r', str(capture), '-w', str(filtered), capture_filter(scope)],
                        capture_output=True, check=True, timeout=5,
                    )
                    frames = subprocess.run(
                        ['tshark', '-r', str(filtered), '-T', 'fields', '-e', 'frame.number'],
                        capture_output=True, check=True, timeout=5,
                    ).stdout.splitlines()
                    self.assertEqual(len(frames), int(allowed))
                    if allowed:
                        verify_internal_packets(capture, scope)
                    else:
                        with self.assertRaises(PermissionError):
                            verify_internal_packets(capture, scope)
