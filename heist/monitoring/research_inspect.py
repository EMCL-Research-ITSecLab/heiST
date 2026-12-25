"""Read one bounded page of packet metadata or events from a verified archive chunk."""
import argparse
from contextlib import closing
import csv
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

from heist.files import maintenance_lock

from .research_archive import KINDS, MAX_CHUNK, _decode_zstd, _positive_id
from .research_receiver import EVENT_LIMIT, HEADER_LIMIT, _timed_out, parse_json
from .research_storage_db import configuration, connect

PAGE_SIZE = 100
RESPONSE_BYTES = 2 * 1024**2
PACKET_PROTOCOLS = ('arp', 'icmp', 'icmpv6', 'dns', 'http', 'tls', 'tcp', 'udp', 'ipv6')
PACKET_FIELDS = (
    'frame.number', 'frame.time_epoch', 'frame.len', 'frame.interface_id', 'frame.protocols',
    'ip.src', 'ipv6.src', 'eth.src', 'ip.dst', 'ipv6.dst', 'eth.dst',
    'tcp.srcport', 'udp.srcport', 'tcp.dstport', 'udp.dstport',
    'tcp.flags', 'tcp.stream', 'udp.stream', 'ip.ttl', 'ipv6.hlim',
    'dns.qry.name', 'tls.handshake.extensions_server_name',
)


def chunk_id(value):
    if not isinstance(value, str) or re.fullmatch('[a-f0-9]{64}', value) is None:
        raise ValueError('Invalid recording chunk')
    return value


def packet_filter(values):
    if not isinstance(values, dict) or set(values) - {'protocol', 'address', 'port'}:
        raise ValueError('Invalid packet filter')
    terms = []
    protocol = values.get('protocol', '')
    if protocol:
        if protocol not in PACKET_PROTOCOLS:
            raise ValueError('Invalid protocol')
        terms.append(protocol)
    address = values.get('address', '')
    if address:
        if not isinstance(address, str) or '%' in address:
            raise ValueError('Invalid address')
        ip = ipaddress.ip_address(address)
        terms.append(f"{'ip' if ip.version == 4 else 'ipv6'}.addr == {ip}")
    port = values.get('port')
    if port not in ('', None):
        if not isinstance(port, str) or not re.fullmatch('[0-9]{1,5}', port) or int(port) > 65535:
            raise ValueError('Invalid port')
        terms.append(f'(tcp.port == {int(port)} || udp.port == {int(port)})')
    return terms


def validate_request(value):
    if set(value) - {'filter'} != {'actor_id', 'subject_id', 'live', 'chunk', 'offset'}:
        raise ValueError('Invalid inspection request')
    actor = _positive_id(value['actor_id'])
    subject = _positive_id(value['subject_id'])
    live, offset = value['live'], value['offset']
    if type(live) is not bool or type(offset) is not int or not 0 <= offset < 2**31 - PAGE_SIZE:
        raise ValueError('Invalid inspection scope or page')
    return actor, subject, live, chunk_id(value['chunk']), offset, packet_filter(value.get('filter', {}))


def _packet(row):
    if len(row) != len(PACKET_FIELDS):
        raise ValueError('Unexpected packet fields')
    (number, epoch, length, interface, layers, ipv4_src, ipv6_src, mac_src, ipv4_dst,
     ipv6_dst, mac_dst, tcp_src, udp_src, tcp_dst, udp_dst, flags, tcp, udp, ttl, hop, dns, tls) = row
    protocols = [layer for layer in layers.split(':') if layer != 'data' and not layer.startswith('_ws.')]
    return {
        'number': int(number), 'at': datetime.fromtimestamp(float(Decimal(epoch)), timezone.utc).isoformat(),
        'bytes': int(length), 'interface': interface, 'layers': layers, 'epoch': epoch,
        'protocol': (protocols[-1] if protocols else '').upper(),
        'source': ipv4_src or ipv6_src or mac_src, 'destination': ipv4_dst or ipv6_dst or mac_dst,
        'source_port': tcp_src or udp_src, 'destination_port': tcp_dst or udp_dst,
        'flags': flags, 'stream': ('TCP ' + tcp if tcp else 'UDP ' + udp if udp else ''),
        'hop_limit': ttl or hop, 'dns_name': dns[:253], 'tls_name': tls[:253],
    }


def packet_rows(path, offset, filters=()):
    # Filters consist exclusively of server-built terms and integer cursors.
    display = ' && '.join((f'frame.number > {offset}', *filters))
    arguments = ['tshark', '-l', '-n', '-r', str(path), '-Y', display, '-T', 'fields',
                 '-E', 'quote=d', '-E', 'occurrence=f']
    if not filters:
        arguments.extend(('-c', str(offset + PAGE_SIZE)))
    for field in PACKET_FIELDS:
        arguments.extend(('-e', field))
    rows = []
    with subprocess.Popen(arguments, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env={**os.environ, 'LC_ALL': 'C', 'WIRESHARK_CONFIG_DIR': str(path.parent)}) as decoder:
        try:
            while raw := decoder.stdout.readline(8193):
                if len(raw) > 8192 or not raw.endswith(b'\n'):
                    raise ValueError('Packet fields exceeded their limit')
                rows.append(_packet(next(csv.reader([raw.decode('utf-8')], delimiter='\t'))))
                if filters and len(rows) > PAGE_SIZE:
                    return rows
            if decoder.wait(timeout=3):
                raise ValueError('Packet decoding failed')
        finally:
            if decoder.poll() is None:
                decoder.kill()
    return rows


def event_rows(path, offset):
    rows = []
    with path.open('rb') as events:
        for index in range(offset + PAGE_SIZE):
            raw = events.readline(EVENT_LIMIT + 1)
            if not raw:
                break
            if len(raw) > EVENT_LIMIT or not raw.endswith(b'\n'):
                raise ValueError('Invalid stored host record')
            if index >= offset:
                item = parse_json(raw)
                rows.append({**{key: item[key] for key in ('at', 'kind', 'summary', 'command') if key in item},
                             'number': index + 1})
    return rows


def inspect(connection, directory, request, *, scratch=None):
    actor, subject, live, key, offset, filters = validate_request(request)

    def authorized_chunk():
        with connection, connection.cursor() as cursor:
            cursor.execute('SELECT * FROM api.research_inspection_chunk(%s,%s,%s,%s)',
                           (actor, subject, live, key))
            return cursor.fetchone()

    index = authorized_chunk()
    if not index:
        raise PermissionError
    attempt, kind, size, total = index
    if kind not in KINDS or not 1 <= size <= MAX_CHUNK or (filters and kind != 'packets'):
        raise ValueError('Invalid recording index')
    if offset >= total:
        return {'kind': kind, 'rows': [], 'next_offset': None}
    folder = directory / 'attempts' / str(attempt) / key
    with (folder / 'manifest.json').open('rb') as source:
        manifest = source.read(HEADER_LIMIT + 1)
    if len(manifest) > HEADER_LIMIT or hashlib.sha256(manifest.removesuffix(b'\n')).hexdigest() != key:
        raise ValueError('Invalid archived manifest')
    metadata = parse_json(manifest)
    if metadata['kind'] != kind or metadata['bytes'] != size or metadata['records'] != total:
        raise ValueError('Stored manifest differs from the verified index')
    with tempfile.TemporaryDirectory(prefix='heist-inspect-', dir=scratch) as staged:
        path = Path(staged) / f'payload.{KINDS[kind]}'
        artifact = folder / f'payload.{KINDS[kind]}.zst'
        if artifact.stat().st_size > size + 512 * 1024:
            raise ValueError('Invalid compressed recording size')
        if _decode_zstd(artifact, path, size) != metadata['sha256']:
            raise ValueError('Stored recording checksum differs')
        result = packet_rows(path, offset, filters) if kind == 'packets' else event_rows(path, offset)
    if not filters and len(result) != min(PAGE_SIZE, total - offset):
        raise ValueError('Stored row count differs from the verified index')
    if authorized_chunk() != index:
        raise PermissionError
    if filters:
        next_offset = result[PAGE_SIZE - 1]['number'] if len(result) > PAGE_SIZE else None
    else:
        next_offset = offset + PAGE_SIZE if total > offset + PAGE_SIZE else None
    return {'kind': kind, 'rows': result[:PAGE_SIZE], 'next_offset': next_offset}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', type=Path, required=True)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--scratch', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        values = configuration(args.environment)
        if values.get('HEIST_RESEARCH_INSPECT_ENABLED') != '1':
            raise PermissionError
        signal.signal(signal.SIGALRM, _timed_out)
        signal.alarm(20)
        raw = sys.stdin.buffer.readline(2049)
        if len(raw) > 2048 or not raw.endswith(b'\n'):
            raise ValueError('Invalid inspection header')
        with maintenance_lock(args.scratch), closing(connect(values)) as connection:
            page = inspect(connection, args.directory, parse_json(raw), scratch=args.scratch)
        encoded = json.dumps(page, separators=(',', ':'), ensure_ascii=False).encode()
        if len(encoded) > RESPONSE_BYTES:
            raise ValueError('Inspection response exceeded its limit')
        sys.stdout.buffer.write(encoded + b'\n')
    except PermissionError:
        print('{"denied":true}')
    except Exception:
        print('Research inspection unavailable', file=sys.stderr)
        return 1
    finally:
        signal.alarm(0)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
