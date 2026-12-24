"""Relay a storage VM's read-only research download over pinned SSH."""
import json
import os
from pathlib import Path
import select
import subprocess
import time

from flask import Response

from .errors import ApiError


def _stop(process):
    if process.poll() is None:
        process.kill()
    process.wait()
    process.stdout.close()


def download(config, actor, attempt):
    ssh_config = Path(config)
    if not ssh_config.is_absolute() or not ssh_config.is_file():
        raise ApiError('Research export unavailable', 503)
    try:
        process = subprocess.Popen(
            ['ssh', '-F', str(ssh_config), '-T', '-o', 'BatchMode=yes',
             '-o', 'StrictHostKeyChecking=yes', '-o', 'ForwardAgent=no',
             '-o', 'ClearAllForwardings=yes', '-o', 'ConnectTimeout=5',
             '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=2',
             '--', 'heist-research-export'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
    except OSError:
        raise ApiError('Research storage unavailable', 503) from None
    try:
        with process.stdin as request:
            request.write(json.dumps({'actor_id': actor, 'attempt_id': attempt}).encode() + b'\n')
        deadline = time.monotonic() + 15
        status = bytearray()
        while len(status) < 3:
            timeout = max(0, deadline - time.monotonic())
            if not select.select([process.stdout], [], [], timeout)[0]:
                raise TimeoutError
            chunk = os.read(process.stdout.fileno(), 3 - len(status))
            if not chunk:
                break
            status.extend(chunk)
        if status != b'OK\n':
            raise OSError
    except OSError:
        _stop(process)
        raise ApiError('Research storage unavailable', 503) from None

    def stream():
        try:
            while chunk := process.stdout.read1(128 * 1024):
                yield chunk
            if process.wait(timeout=5):
                raise OSError('Research transfer interrupted')
        finally:
            _stop(process)

    response = Response(stream(), mimetype='application/zstd')
    response.headers['Content-Disposition'] = f'attachment; filename="heist-attempt-{attempt}.tar.zst"'
    response.call_on_close(lambda: _stop(process))
    return response
