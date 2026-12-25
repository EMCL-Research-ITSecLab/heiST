"""Private storage-side primitives for closed, assignment-scoped recordings."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from heist.files import fsync_directory, private_directory, sha256, write_file, write_json
from .training import eligibility

GIB = 1024**3
MAX_CHUNK = 64 * 1024**2
MAX_ENCODED_CHUNK = MAX_CHUNK + 512 * 1024
RECEIPT_PENDING = '.receipt-pending'
KINDS = {'packets': 'pcapng', 'host-events': 'jsonl'}


class ArchiveFull(RuntimeError):
    """The receiver cannot accept a chunk without using reserved storage."""


def _positive_id(value):
    if type(value) is not int or not 1 <= value < 2**63:
        raise ValueError('Invalid recording identifier')
    return value


def _timestamp(value):
    if not isinstance(value, str):
        raise ValueError('Missing recording timestamp')
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError('Recording timestamps require a timezone')
    return result.astimezone(timezone.utc)


def _copy_exact(stream, output, size):
    checksum = hashlib.sha256()
    remaining = size
    with output.open('xb') as destination:
        while remaining:
            data = stream.read(min(remaining, 1024**2))
            if not data:
                raise ValueError('Recording transfer ended early')
            if len(data) > remaining:
                raise ValueError('Recording exceeds declared size')
            remaining -= len(data)
            checksum.update(data)
            destination.write(data)
        if stream.read(1):
            raise ValueError('Recording exceeds declared size')
        destination.flush()
        os.fsync(destination.fileno())
    return checksum.hexdigest()


def _decode_zstd(compressed, payload, size):
    with compressed.open('rb') as source:
        if source.read(4) != b'\x28\xb5\x2f\xfd':
            raise ValueError('Expected a zstd recording frame')
    with subprocess.Popen(['zstd', '-qd', '-M64MB', '-c', '--', str(compressed)],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as decoder:
        try:
            checksum = _copy_exact(decoder.stdout, payload, size)
            if decoder.wait(timeout=30):
                raise ValueError('Invalid zstd recording')
        except BaseException:
            decoder.kill()
            decoder.wait()
            raise
    return checksum


def _wire_chunks(stream, maximum):
    remaining = maximum
    while chunk := stream.read(min(remaining + 1, 1024**2)):
        if len(chunk) > remaining:
            raise ValueError('Compressed recording exceeds size limit')
        remaining -= len(chunk)
        yield chunk


def _copy_wire(stream, output, maximum):
    with output.open('xb') as destination:
        for chunk in _wire_chunks(stream, maximum):
            destination.write(chunk)
        destination.flush()
        os.fsync(destination.fileno())


class ResearchArchive:
    """Receives one bounded closed chunk without a source-side archive copy.

    Callers must authenticate the collector, verify assignment identity and
    implement fresh authoritative policy reads. Only reviewed collectors may
    supply manifests. This class does not grant authorization or run capture.
    """

    def __init__(self, directory, *, quota=256 * GIB, reserve=100 * GIB):
        if type(quota) is not int or quota <= 0 or type(reserve) is not int or reserve < 0:
            raise ValueError('Invalid research storage limits')
        path = Path(directory)
        if path.name != 'research':
            raise ValueError('Use a dedicated research directory')
        self.root = private_directory(path)
        self.attempts = private_directory(self.root / 'attempts')
        self.audit = private_directory(self.root / 'audit')
        self.quota = quota
        self.reserve = reserve

    @contextmanager
    def _lock(self):
        fd = os.open(self.root / 'archive.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'rb') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield

    def _used(self):
        return sum(path.stat().st_size for path in self.attempts.glob('*/*/*')
                   if path.is_file())

    def _check_policy(self, manifest, preferences, enabled, now):
        if enabled is not True:
            raise PermissionError('training_disabled')
        current = preferences()
        allowed, reason = eligibility(manifest, current, enabled=enabled, now=now)
        if not allowed:
            raise PermissionError(reason)

    def receive(self, manifest, stream, *, preferences, verify_payload, enabled=False, clock=None,
                wire_zstd=False, commit_receipt=None, reverify_existing=False):
        """Check authority, size, checksum and format before publishing a chunk.

        `verify_payload(path, kind)` must independently parse the closed file.
        The preference callback runs again after transfer and parsing.
        A receipt callback returns False only for a definitive policy rejection.
        """
        clock = clock or (lambda: datetime.now(timezone.utc))
        attempt = _positive_id(manifest['attempt_id'])
        _positive_id(manifest['instance_id'])
        _positive_id(manifest['source_id'])
        kind = manifest['kind']
        if kind not in KINDS:
            raise ValueError('Unknown recording stream')
        size = manifest['bytes']
        if type(size) is not int or not 1 <= size <= MAX_CHUNK:
            raise ValueError('Invalid recording chunk size')
        start = _timestamp(manifest['started_at'])
        end = _timestamp(manifest['ended_at'])
        if not start < end:
            raise ValueError('Invalid recording interval')
        digest = manifest['sha256']
        if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
            raise ValueError('Invalid recording checksum')
        serialized = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
        if len(serialized) > 65536:
            raise ValueError('Recording manifest exceeds size limit')
        chunk_id = hashlib.sha256(serialized).hexdigest()

        with self._lock():
            # Sweep incomplete transfers left by a crashed receiver. No other
            # process can write here while this lock is held.
            for pending in self.attempts.glob('.pending-*'):
                shutil.rmtree(pending)
            self._check_policy(manifest, preferences, enabled, clock())
            if (self.audit / f'deleted-{attempt}.json').exists():
                raise ValueError('Recording has already been deleted')
            directory = private_directory(self.attempts / str(attempt))
            destination = directory / chunk_id
            wire_limit = min(MAX_ENCODED_CHUNK, size + 512 * 1024)
            if destination.exists():
                if wire_zstd:
                    for _ in _wire_chunks(stream, wire_limit):
                        pass
                if reverify_existing:
                    with tempfile.TemporaryDirectory(prefix='.pending-', dir=self.attempts) as pending:
                        raw = Path(pending) / f'payload.{KINDS[kind]}'
                        existing = destination / f'payload.{KINDS[kind]}.zst'
                        if _decode_zstd(existing, raw, size) != digest:
                            raise ValueError('Stored recording checksum differs')
                        verify_payload(raw, kind)
                if commit_receipt is not None:
                    if not commit_receipt(chunk_id):
                        raise PermissionError('recording_authorization_changed')
                    self._clear_pending_receipt(destination)
                return chunk_id
            # Staging briefly holds both the original and the compressed frame.
            temporary_bytes = size + wire_limit
            if (self._used() >= self.quota
                    or shutil.disk_usage(self.root).free < self.reserve + temporary_bytes + 131072):
                raise ArchiveFull('Research storage quota or backup reserve reached')
            with tempfile.TemporaryDirectory(prefix='.pending-', dir=self.attempts) as pending:
                stage = Path(pending)
                payload = stage / f'payload.{KINDS[kind]}'
                compressed = payload.with_suffix(payload.suffix + '.zst')
                if wire_zstd:
                    _copy_wire(stream, compressed, wire_limit)
                    checksum = _decode_zstd(compressed, payload, size)
                else:
                    checksum = _copy_exact(stream, payload, size)
                if checksum != digest:
                    raise ValueError('Recording checksum differs')
                verify_payload(payload, kind)
                if not wire_zstd:
                    with compressed.open('xb') as output:
                        subprocess.run(['zstd', '-q', '-19', '-T1', '-c', '--', str(payload)],
                                       check=True, stdout=output, stderr=subprocess.PIPE, timeout=180)
                        output.flush()
                        os.fsync(output.fileno())
                    subprocess.run(['zstd', '-q', '-t', '--', str(compressed)], check=True,
                                   stderr=subprocess.PIPE, timeout=180)
                payload.unlink()
                write_file(stage / 'manifest.json', serialized + b'\n')
                write_json(stage / 'storage.json', {
                    'codec': 'zstd', 'bytes': compressed.stat().st_size,
                    'sha256': sha256(compressed),
                })
                if commit_receipt is not None:
                    write_file(stage / RECEIPT_PENDING, b'')
                if self._used() + sum(file.stat().st_size for file in stage.iterdir()) > self.quota:
                    raise ArchiveFull('Research storage quota reached')
                self._check_policy(manifest, preferences, enabled, clock())
                stage.rename(destination)
                fsync_directory(directory)
                fsync_directory(self.attempts)
                if commit_receipt is not None:
                    if not commit_receipt(chunk_id):
                        shutil.rmtree(destination)
                        fsync_directory(directory)
                        raise PermissionError('recording_authorization_changed')
                    self._clear_pending_receipt(destination)
        return chunk_id

    @staticmethod
    def _clear_pending_receipt(destination):
        (destination / RECEIPT_PENDING).unlink(missing_ok=True)
        fsync_directory(destination)

    def reconcile_receipt(self, receipt_exists, *, clock=time.time):
        """Resolve one uncertain commit while excluding active receivers."""
        with self._lock():
            stale_before = clock() - 300
            for marker in self.attempts.glob(f'*/*/{RECEIPT_PENDING}'):
                if marker.stat().st_mtime > stale_before:
                    continue
                chunk = marker.parent
                directory = chunk.parent
                if not re.fullmatch('[1-9][0-9]{0,18}', directory.name):
                    continue
                if not re.fullmatch('[a-f0-9]{64}', chunk.name):
                    continue
                if receipt_exists(_positive_id(int(directory.name)), chunk.name):
                    self._clear_pending_receipt(chunk)
                else:
                    shutil.rmtree(chunk)
                    fsync_directory(directory)
                return True
            return False

    def delete(self, attempt, *, actor_id, now=None):
        """Purge only recording chunks. The caller checks permission first."""
        attempt = _positive_id(attempt)
        _positive_id(actor_id)
        now = now or datetime.now(timezone.utc)
        with self._lock():
            directory = self.attempts / str(attempt)
            tombstone = self.audit / f'deleted-{attempt}.json'
            if not tombstone.exists():
                if not directory.is_dir():
                    raise KeyError('Recording not found')
                write_json(tombstone, {'attempt_id': attempt, 'actor_id': actor_id,
                                       'requested_at': now.isoformat(), 'status': 'pending'})
            receipt = json.loads(tombstone.read_text())
            if receipt['status'] != 'deleted':
                if directory.exists():
                    shutil.rmtree(directory)
                    fsync_directory(self.attempts)
                write_json(tombstone, {**receipt, 'status': 'deleted',
                                       'completed_at': now.isoformat()})
