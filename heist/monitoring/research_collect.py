"""Collect one short, verified sample from an active challenge source."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
import tempfile
import time

from heist.files import private_directory, sha256, write_json
from .research_archive import MAX_CHUNK, _positive_id
from .research_packet_scope import capture_filter, packet_scope
from .research_receiver import EVENT_LIMIT, _timed_out, packet_metadata, verify_payload
from .research_sender import send
from .research_storage_db import configuration, connect


SECONDS = 30


def source_binding(connection, kind, source):
    with connection, connection.cursor() as cursor:
        cursor.execute('SELECT * FROM api.research_collect_source(%s,%s)', (kind, source))
        scopes = cursor.fetchall()
    if len(scopes) != 1:
        raise PermissionError('Source is not assigned to a single eligible attempt')
    return scopes[0]


def tap_bindings(bridge, guests, *, interfaces=Path('/sys/class/net')):
    if not isinstance(bridge, str) or not re.fullmatch('vrt[0-9a-f]{7}', bridge):
        raise ValueError('Expected an isolated heiST bridge')
    bridge_path = interfaces / bridge
    bridge_index = int((bridge_path / 'ifindex').read_text())
    ports = {}
    for port in (bridge_path / 'brif').iterdir():
        name = port.name
        match = re.fullmatch(r'tap([1-9][0-9]*)i([0-9]|[12][0-9]|30)', name)
        if not match:
            raise PermissionError('Bridge contains a port outside the supported guest topology')
        guest = int(match[1])
        if guest not in guests or guest in ports:
            raise PermissionError('Bridge ports do not match the assigned guests')
        port_path = interfaces / name
        if not (port_path / 'tun_flags').is_file() or (port_path / 'master').resolve() != bridge_path.resolve():
            raise PermissionError('Bridge member is not a local guest TAP')
        ports[guest] = (name, int((port_path / 'ifindex').read_text()))
    if not guests or set(ports) != set(guests):
        raise PermissionError('Bridge topology is incomplete')
    return bridge_index, tuple(ports[guest] for guest in sorted(ports))


def packets(path, check_scope, bridge, guests, scope):
    before = tap_bindings(bridge, guests)
    args = ['dumpcap', '-q', '-n', '-a', f'duration:{SECONDS}', '-a', 'filesize:64000', '-w', str(path), '-f', capture_filter(scope)]
    for interface, _ in before[1]:
        args.extend(('-i', interface))
    check_scope()
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as process:
        try:
            while True:
                try:
                    code = process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    code = None
                check_scope()
                if tap_bindings(bridge, guests) != before:
                    raise PermissionError('Bridge topology changed during capture')
                if code is not None:
                    if code:
                        raise ValueError('Packet capture failed')
                    break
        except BaseException:
            process.kill()
            raise
    count, _, _ = packet_metadata(path)
    return count


def host_events(path, check_scope, stream, deadline):
    count = 0
    size = 0
    pending = b''
    with path.open('xb') as output:
        while time.monotonic() < deadline:
            check_scope()
            if not select.select([stream], [], [], min(1, max(0, deadline - time.monotonic())))[0]:
                continue
            block = os.read(stream.fileno(), EVENT_LIMIT)
            if not block:
                if pending:
                    raise ValueError('Truncated host event')
                break
            records = (pending + block).split(b'\n')
            pending = records.pop()
            if len(pending) >= EVENT_LIMIT:
                raise ValueError('Oversized host event')
            for raw in records:
                length = len(raw) + 1
                if length > EVENT_LIMIT or size + length > MAX_CHUNK:
                    raise ValueError('Host event chunk is too large')
                output.write(raw + b'\n')
                size += length
                count += 1
    return count


def deliver(ssh_config, manifest, payload):
    if not ssh_config.is_absolute() or not ssh_config.is_file():
        raise ValueError('Configure the SSH destination for the storage receiver')
    args = ['ssh', '-F', str(ssh_config), '-T', '-o', 'BatchMode=yes',
            '-o', 'StrictHostKeyChecking=yes', '-o', 'ForwardAgent=no',
            '-o', 'ClearAllForwardings=yes', '-o', 'ConnectTimeout=5',
            '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=2',
            '--', 'heist-research-receiver']
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as receiver:
        try:
            with receiver.stdin as target:
                send(manifest, payload, target)
            response = receiver.stdout.readline(1025)
            if len(response) > 1024 or receiver.wait(timeout=30):
                raise ValueError('Storage rejected the recording')
            data = json.loads(response)
            expected = json.loads(manifest.read_text())
            encoded = json.dumps(expected, sort_keys=True, separators=(',', ':')).encode()
            if (data.get('attempt_id') != str(expected['attempt_id'])
                    or data.get('chunk_id') != hashlib.sha256(encoded).hexdigest()):
                raise ValueError('Invalid storage receipt')
        except BaseException:
            receiver.kill()
            raise
    return data


def collect(connection, directory, ssh_config, kind, source, stream):
    identity = source_binding(connection, kind, source)
    bridge, guests = identity[4:]

    def check_scope():
        if source_binding(connection, kind, source) != identity:
            raise PermissionError('Capture assignment changed')

    directory = private_directory(directory)
    with tempfile.TemporaryDirectory(prefix='chunk-', dir=directory) as temporary:
        root = Path(temporary)
        start = datetime.now(timezone.utc)
        path = root / ('packets.pcapng' if kind == 'packets' else 'host.jsonl')
        if kind == 'packets':
            scope = packet_scope(connection, *identity[:2], source)
            count = packets(path, check_scope, bridge, guests, scope)
        else:
            count = host_events(path, check_scope, stream, time.monotonic() + SECONDS)
        end = datetime.now(timezone.utc)
        if not count:
            return None
        check_scope()
        return publish_chunk(root, path, ssh_config, kind, source, identity, start, end, count)


def publish_chunk(root, path, ssh_config, kind, source, identity, start, end, count):
    attempt, instance, user, revision = identity[:4]
    metadata = {
        'schema': 1, 'purpose': 'training', 'scope': 'isolated-instance',
        'participants_complete': True, 'closed': True,
        'participants': [{'user_id': user, 'preference_revision': revision}],
        'attempt_id': attempt, 'instance_id': instance, 'source_id': source, 'kind': kind,
        'started_at': start.isoformat(), 'ended_at': end.isoformat(), 'records': count,
        'dropped': None, 'bytes': path.stat().st_size, 'sha256': sha256(path),
    }
    verify_payload(path, kind, metadata)
    manifest = root / 'manifest.json'
    write_json(manifest, metadata)
    return deliver(ssh_config, manifest, path)


def _interrupted(_signum, _frame):
    raise InterruptedError('Collection interrupted')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', type=Path, required=True)
    parser.add_argument('--spool', type=Path, required=True)
    parser.add_argument('--ssh-config', type=Path, required=True)
    parser.add_argument('--kind', choices=('packets', 'host-events'), required=True)
    parser.add_argument('--source', type=int, required=True)
    args = parser.parse_args(argv)
    try:
        values = configuration(args.environment)
        if values.get('HEIST_TRAINING_CAPTURE_ENABLED') != '1':
            raise PermissionError('Collection disabled')
        signal.signal(signal.SIGALRM, _timed_out)
        signal.signal(signal.SIGTERM, _interrupted)
        signal.alarm(300)
        with closing(connect(values)) as connection:
            result = collect(connection, args.spool, args.ssh_config, args.kind,
                             _positive_id(args.source), sys.stdin.buffer)
    except Exception:
        print('Research collection unavailable', file=sys.stderr)
        return 1
    finally:
        signal.alarm(0)
    if result:
        print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
