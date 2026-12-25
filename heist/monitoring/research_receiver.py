"""Receive one closed zstd research chunk under a restricted SSH command."""
import argparse
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
import json
import os
import signal
from pathlib import Path
import subprocess
import sys

from .research_archive import ArchiveFull, ResearchArchive, _positive_id, _timestamp
from .research_packet_scope import packet_scope, verify_internal_packets
from .research_storage_db import configuration, connect

HEADER_LIMIT = 65536
EVENT_LIMIT = 16384
TRANSFER_TIMEOUT = 240
MANIFEST_FIELDS = {
    'schema', 'purpose', 'scope', 'participants_complete', 'closed', 'participants',
    'started_at', 'ended_at', 'attempt_id', 'instance_id', 'source_id', 'kind',
    'sha256', 'bytes', 'records', 'dropped',
}
HOST_KINDS = {'command', 'process', 'authentication', 'powershell'}


def parse_json(raw):
    def unique(pairs):
        parsed = {}
        for key, value in pairs:
            if key in parsed:
                raise ValueError('Duplicate recording field')
            parsed[key] = value
        return parsed
    result = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
    if not isinstance(result, dict):
        raise ValueError('Expected a recording object')
    return result


def read_manifest(stream):
    header = stream.readline(HEADER_LIMIT + 1)
    if not header.endswith(b'\n') or len(header) > HEADER_LIMIT:
        raise ValueError('Invalid recording header')
    result = parse_json(header)
    if set(result) != MANIFEST_FIELDS:
        raise ValueError('Invalid recording metadata')
    participants = result['participants']
    if (not isinstance(participants, list) or len(participants) != 1
            or not isinstance(participants[0], dict)
            or set(participants[0]) != {'user_id', 'preference_revision'}):
        raise ValueError('This receiver supports a single assigned participant')
    _positive_id(participants[0]['user_id'])
    _positive_id(participants[0]['preference_revision'])
    _positive_id(result['records'])
    if result['dropped'] is not None and (type(result['dropped']) is not int or not 0 <= result['dropped'] < 2**63):
        raise ValueError('Invalid recording loss count')
    length = _timestamp(result['ended_at']) - _timestamp(result['started_at'])
    if not timedelta(0) < length <= timedelta(minutes=10):
        raise ValueError('Recording interval exceeds the rotation limit')
    return result


def _host_records(source, start, end):
    count = 0
    with source.open('rb') as stream:
        while raw := stream.readline(EVENT_LIMIT + 1):
            if len(raw) > EVENT_LIMIT or not raw.endswith(b'\n'):
                raise ValueError('Invalid host record size or framing')
            event = parse_json(raw)
            if (set(event) - {'at', 'kind', 'summary', 'command'}
                    or event.get('kind') not in HOST_KINDS
                    or not isinstance(event.get('summary'), str)
                    or not isinstance(event.get('command', ''), str)):
                raise ValueError('Invalid host event')
            if not start <= _timestamp(event['at']) <= end:
                raise ValueError('Host event is outside the chunk interval')
            count += 1
    return count


def packet_metadata(source):
    report = subprocess.run(
        ['capinfos', '-T', '-r', '-t', '-c', '-S', '-a', '-e', str(source)],
        check=True, capture_output=True, text=True, timeout=30,
        env={**os.environ, 'LC_ALL': 'C'},
    )
    fields = report.stdout.strip().split('\t')
    if len(fields) != 5 or fields[1] != 'pcapng':
        raise ValueError('Expected a closed PCAPNG recording')
    count = int(fields[2])
    if not count:
        return 0, None, None
    first, last = map(Decimal, fields[3:])
    return count, first, last


def _packet_records(source, start, end):
    count, first, last = packet_metadata(source)
    if count and not Decimal(str(start.timestamp())) <= first <= last <= Decimal(str(end.timestamp())):
        raise ValueError('Packet timestamp is outside the chunk interval')
    return count


def verify_payload(source, kind, manifest):
    start = _timestamp(manifest['started_at'])
    end = _timestamp(manifest['ended_at'])
    count = (_host_records if kind == 'host-events' else _packet_records)(source, start, end)
    if count != manifest['records']:
        raise ValueError('Recording count differs from the manifest')


def receive(connection, archive, stream, *, enabled=False, clock=None):
    if enabled is not True:
        raise PermissionError('training_disabled')
    manifest = read_manifest(stream)
    parameters = tuple(manifest[key] for key in
                       ('attempt_id', 'instance_id', 'kind', 'source_id', 'started_at', 'ended_at'))
    participant = manifest['participants'][0]
    attempt, instance, kind, source, _, _ = parameters
    for identifier in (attempt, instance, source):
        _positive_id(identifier)
    if kind not in ('host-events', 'packets'):
        raise ValueError('Unknown recording stream')

    def preferences():
        with connection, connection.cursor() as cursor:
            cursor.execute('SELECT user_id,opted_out,revision,updated_at FROM api.research_receive_policy(%s,%s,%s,%s,%s,%s)',
                           parameters)
            record = cursor.fetchone()
        if record is None:
            return {}
        user, opted_out, revision, updated_at = record
        return {user: {'opted_out': opted_out, 'revision': revision, 'updated_at': updated_at}}

    def verify(path, kind):
        verify_payload(path, kind, manifest)
        if kind == 'packets':
            verify_internal_packets(path, packet_scope(connection, attempt, instance, source))

    def commit_receipt(chunk_id):
        function = 'research_commit_internal_packet' if kind == 'packets' else 'research_commit_chunk'
        with connection, connection.cursor() as cursor:
            cursor.execute(f'SELECT api.{function}(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)', (
                *parameters, participant['user_id'], participant['preference_revision'], chunk_id,
                manifest['records'], manifest['dropped'], manifest['bytes'],
            ))
            return cursor.fetchone() == (True,)

    chunk_id = archive.receive(
        manifest, stream, preferences=preferences, wire_zstd=True, enabled=True, clock=clock,
        verify_payload=verify, commit_receipt=commit_receipt, reverify_existing=kind == 'packets',
    )
    return {'attempt_id': str(attempt), 'chunk_id': chunk_id}


def _timed_out(_signum, _frame):
    raise TimeoutError('Recording transfer timed out')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', type=Path, required=True)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        values = configuration(args.environment)
        if values.get('HEIST_TRAINING_CAPTURE_ENABLED') != '1':
            raise PermissionError('training_disabled')
        signal.signal(signal.SIGALRM, _timed_out)
        signal.alarm(TRANSFER_TIMEOUT)
        with closing(connect(values)) as connection:
            receipt = receive(connection, ResearchArchive(args.directory), sys.stdin.buffer, enabled=True)
    except Exception as error:
        # A forced SSH command must not expose private paths, records or SQL args.
        code = ('capacity' if isinstance(error, ArchiveFull) else
                'policy' if isinstance(error, PermissionError) else 'recording_rejected')
        print(json.dumps({'error': code}), file=sys.stderr)
        return 1
    finally:
        signal.alarm(0)
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
