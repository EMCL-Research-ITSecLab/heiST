"""Frame a closed research chunk as a zstd stream for the storage receiver."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import sys

from heist.files import sha256
from .research_archive import MAX_CHUNK
from .research_receiver import HEADER_LIMIT, parse_json, read_manifest


def send(manifest, payload, output):
    with manifest.open('rb') as metadata:
        body = metadata.read(HEADER_LIMIT + 1)
    if len(body) >= HEADER_LIMIT:
        raise ValueError('Recording manifest exceeds size limit')
    header = json.dumps(parse_json(body), sort_keys=True, separators=(',', ':')).encode() + b'\n'
    details = read_manifest(io.BytesIO(header))
    if (payload.is_symlink() or not payload.is_file() or payload.stat().st_size != details['bytes']
            or not 1 <= details['bytes'] <= MAX_CHUNK or sha256(payload) != details['sha256']):
        raise ValueError('Recording does not match the closed chunk manifest')
    output.write(header)
    output.flush()
    subprocess.run(['zstd', '-q', '-19', '-T1', '-c', '--', str(payload)],
                   stdout=output, check=True, timeout=180)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--payload', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        send(args.manifest, args.payload, sys.stdout.buffer)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print('Research chunk could not be sent', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
