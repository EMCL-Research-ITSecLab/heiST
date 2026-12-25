"""Stream a private, authorized attempt from the storage VM as tar.zst."""
import argparse
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path
import re
import signal
from shutil import which
import subprocess
import sys
import tarfile

from heist.files import sha256
from .research_archive import KINDS, MAX_CHUNK, _positive_id
from .research_receiver import _timed_out, parse_json
from .research_storage_db import configuration, connect


def _transport_process(arguments, **settings):
    return subprocess.Popen(arguments, stderr=subprocess.DEVNULL, **settings)


def _tar_json(output, name, data):
    raw = json.dumps(data, sort_keys=True, separators=(',', ':')).encode() + b'\n'
    member = tarfile.TarInfo(name)
    member.mode = 0o600
    member.size = len(raw)
    output.addfile(member, io.BytesIO(raw))


def _open_chunk(directory, chunk, kind, size):
    if not re.fullmatch('[a-f0-9]{64}', chunk) or kind not in KINDS or not 1 <= size <= MAX_CHUNK:
        raise ValueError('Invalid verified chunk')
    source = directory / chunk
    with (source / 'manifest.json').open('rb') as metadata:
        raw = metadata.read(65537)
    if len(raw) > 65536 or hashlib.sha256(raw.removesuffix(b'\n')).hexdigest() != chunk:
        raise ValueError('Invalid stored manifest')
    manifest = parse_json(raw)
    if manifest['kind'] != kind or manifest['bytes'] != size:
        raise ValueError('Recording index disagrees with storage')
    artifact = source / f'payload.{KINDS[kind]}.zst'
    stored = json.loads((source / 'storage.json').read_text())
    if artifact.stat().st_size != stored['bytes'] or stored['bytes'] > size + 512 * 1024:
        raise ValueError('Stored recording size differs')
    return artifact, manifest, stored


def _add_chunk(output, directory, chunk, kind, size):
    artifact, manifest, stored = _open_chunk(directory, chunk, kind, size)
    if sha256(artifact) != stored['sha256']:
        raise ValueError('Stored recording checksum differs')
    manifest.pop('participants')
    _tar_json(output, f'{chunk}/manifest.json', manifest)
    member = tarfile.TarInfo(f'{chunk}/payload.{KINDS[kind]}')
    member.mode = 0o600
    member.size = size
    with _transport_process(['zstd', '-qd', '-M64MB', '-c', '--', str(artifact)],
                            stdout=subprocess.PIPE) as decoder:
        try:
            output.addfile(member, decoder.stdout)
            if decoder.stdout.read(1) or decoder.wait(timeout=30):
                raise ValueError('Stored recording could not be decoded')
        except BaseException:
            decoder.kill()
            raise


def export(connection, directory, request, output):
    probe = request.get('probe') is True
    if set(request) != ({'actor_id', 'attempt_id', 'probe'} if probe else {'actor_id', 'attempt_id'}):
        raise ValueError('Invalid export request')
    actor = _positive_id(request['actor_id'])
    attempt = _positive_id(request['attempt_id'])

    def check_authority():
        with connection, connection.cursor() as cursor:
            cursor.execute('SELECT api.research_export_authorized(%s,%s)', (actor, attempt))
            if cursor.fetchone() != (True,):
                raise PermissionError('Export authorization changed')

    source = directory / 'attempts' / str(attempt)
    if probe:
        check_authority()
    else:
        with connection, connection.cursor() as cursor:
            cursor.execute('SELECT chunk_id,kind,raw_bytes FROM api.research_begin_export(%s,%s)', (actor, attempt))
            chunks = cursor.fetchall()
        if not chunks:
            raise PermissionError('Export unavailable')
        check_authority()
        _open_chunk(source, *chunks[0])
    if probe:
        if not which('zstd'):
            raise OSError('Export compressor unavailable')
        output.write(b'OK\n')
        output.flush()
        return
    with _transport_process(['zstd', '-q', '-19', '-T1', '--check', '-c'], stdin=subprocess.PIPE, stdout=output) as encoder:
        try:
            output.write(b'OK\n')
            output.flush()
            with tarfile.open(fileobj=encoder.stdin, mode='w|') as archive:
                _tar_json(archive, 'attempt.json', {'schema': 1, 'attempt_id': str(attempt),
                                                   'chunks': len(chunks)})
                for chunk, kind, size in chunks:
                    check_authority()
                    _add_chunk(archive, source, chunk, kind, size)
                check_authority()
            encoder.stdin.close()
            if encoder.wait(timeout=180):
                raise ValueError('Export compression failed')
        except BaseException:
            encoder.kill()
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', type=Path, required=True)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        values = configuration(args.environment)
        if values.get('HEIST_RESEARCH_EXPORT_ENABLED') != '1':
            raise PermissionError('Export unavailable')
        signal.signal(signal.SIGALRM, _timed_out)
        signal.alarm(3600)
        raw = sys.stdin.buffer.readline(1025)
        if len(raw) > 1024 or not raw.endswith(b'\n'):
            raise ValueError('Invalid export request')
        with closing(connect(values)) as connection:
            export(connection, args.directory, parse_json(raw), sys.stdout.buffer)
    except Exception:
        print('Research export unavailable', file=sys.stderr)
        return 1
    finally:
        signal.alarm(0)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
