"""Replay a verified, privately exported packet chunk in offline analyzers."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

from heist.files import fsync_directory, sha256
from .research_archive import MAX_CHUNK
from .research_receiver import HEADER_LIMIT, parse_json


ENGINE = {
    'zeek': ('zeek --version > version.txt 2>&1; '
             'zeek -C -r /capture.pcapng LogAscii::use_json=T >&2; '
             "find . -type f -name '*.log' -print0 | tar -cf - /provenance.json version.txt --null -T -"),
    'suricata': ('suricata -V > version.txt 2>&1; '
                 'suricata -c /engine.yaml -S /rules.rules -r /capture.pcapng -l /scratch >&2; '
                 'tar -cf - /provenance.json -- version.txt eve.json'),
}


def file_mount(source, destination):
    source = source.resolve(strict=True)
    if not source.is_file() or ',' in str(source):
        raise ValueError('Use a regular input file with a valid mount path')
    return ['--mount', f'type=bind,src={source},dst={destination},readonly']


def analyze(chunk, output, engine, image, *, configuration=None, rules=None):
    if engine not in ENGINE or re.fullmatch(r'sha256:[a-f0-9]{64}', image) is None:
        raise ValueError('Use a supported analyzer and an immutable local image ID')
    with (chunk / 'manifest.json').open('rb') as metadata:
        raw = metadata.read(HEADER_LIMIT + 1)
    if len(raw) > HEADER_LIMIT:
        raise ValueError('Export manifest exceeds the size limit')
    manifest = parse_json(raw)
    capture = chunk / 'payload.pcapng'
    if (manifest['kind'] != 'packets' or not 1 <= manifest['bytes'] <= MAX_CHUNK
            or capture.stat().st_size != manifest['bytes'] or sha256(capture) != manifest['sha256']):
        raise ValueError('Packet capture does not match the exported manifest')
    if not output.name.endswith('.tar.zst') or output.exists():
        raise ValueError('Use a new .tar.zst output path')
    name = 'heist-research-' + secrets.token_hex(12)
    args = ['docker', 'run', '--rm', '--pull=never', '--name', name, '--network', 'none',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--read-only',
            '--pids-limit', '64', '--memory', '768m', '--cpus', '1',
            '--user', f'{os.getuid()}:{os.getgid()}', '--workdir', '/scratch',
            '--tmpfs', '/scratch:size=256m,mode=1777,noexec,nosuid,nodev',
            '--tmpfs', '/tmp:size=16m,mode=1777,noexec,nosuid,nodev',
            *file_mount(capture, '/capture.pcapng')]
    if engine == 'suricata':
        if configuration is None or rules is None:
            raise ValueError('Supply the reviewed Suricata configuration and rule file')
        args.extend(file_mount(configuration, '/engine.yaml') + file_mount(rules, '/rules.rules'))
    if engine == 'zeek' and (configuration is not None or rules is not None):
        raise ValueError('Use the Zeek policy baked into the pinned image')
    provenance = {
        'engine': engine, 'image': image, 'attempt_id': str(manifest['attempt_id']),
        'capture_sha256': manifest['sha256'],
        'configuration_sha256': sha256(configuration) if configuration else None,
        'rules_sha256': sha256(rules) if rules else None,
    }
    # The helper and all raw inputs are read-only in the container. Every
    # derived record is written to a size-limited tmpfs before compression.
    with tempfile.TemporaryDirectory(prefix='.analysis-', dir=output.parent) as temporary:
        root = Path(temporary)
        archived = root / 'analysis.tar.zst'
        metadata = root / 'provenance.json'
        metadata.write_text(json.dumps(provenance, sort_keys=True) + '\n')
        args.extend(file_mount(metadata, '/provenance.json'))
        args.extend(['--entrypoint', '/bin/sh', image, '-euc', ENGINE[engine]])
        try:
            descriptor = os.open(archived, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, 'wb') as target:
                with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
                    try:
                        subprocess.run(['zstd', '-q', '-19', '-T1', '-c'], stdin=process.stdout,
                                       stdout=target, check=True, timeout=300)
                        if process.wait(timeout=10):
                            raise RuntimeError('Offline analyzer failed')
                    finally:
                        if process.poll() is None:
                            process.kill()
                target.flush()
                os.fsync(target.fileno())
            os.link(archived, output)
            fsync_directory(output.parent)
        finally:
            subprocess.run(['docker', 'rm', '-f', name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False, timeout=10)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chunk', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--engine', choices=ENGINE, required=True)
    parser.add_argument('--image', required=True)
    parser.add_argument('--configuration', type=Path)
    parser.add_argument('--rules', type=Path)
    args = parser.parse_args(argv)
    try:
        analyze(args.chunk, args.output, args.engine, args.image,
                configuration=args.configuration, rules=args.rules)
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError):
        parser.exit(1, 'Isolated research analysis failed\n')


if __name__ == '__main__':
    main()
