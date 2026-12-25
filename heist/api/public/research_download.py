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


def storage_command(config, alias):
    ssh_config = Path(config)
    if not ssh_config.is_absolute() or not ssh_config.is_file():
        raise ApiError('Research storage unavailable', 503)
    try:
        return subprocess.Popen(
            ['ssh', '-F', str(ssh_config), '-T', '-o', 'BatchMode=yes',
             '-o', 'StrictHostKeyChecking=yes', '-o', 'ForwardAgent=no',
             '-o', 'ClearAllForwardings=yes', '-o', 'ConnectTimeout=5',
             '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=2',
             '--', alias],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
    except OSError:
        raise ApiError('Research storage unavailable', 503) from None


def _start(config, actor, attempt, *, probe=False):
    process = storage_command(config, 'heist-research-export')
    try:
        payload = {'actor_id': actor, 'attempt_id': attempt}
        if probe:
            payload['probe'] = True
        with process.stdin as request:
            request.write(json.dumps(payload).encode() + b'\n')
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
        if probe and process.wait(timeout=max(0.01, deadline - time.monotonic())) != 0:
            raise OSError
    except (OSError, subprocess.TimeoutExpired):
        _stop(process)
        raise ApiError('Research storage unavailable', 503) from None
    return process


def check_export(config, actor, attempt):
    _stop(_start(config, actor, attempt, probe=True))


def download(config, actor, attempt):
    process = _start(config, actor, attempt)

    def stream():
        try:
            while chunk := process.stdout.read1(128 * 1024):
                yield chunk
            if process.wait(timeout=5):
                raise OSError('Research transfer interrupted')
        finally:
            _stop(process)

    response = Response(stream(), mimetype='application/zstd')
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['Content-Disposition'] = f'attachment; filename="heist-attempt-{attempt}.tar.zst"'
    response.call_on_close(lambda: _stop(process))
    return response
