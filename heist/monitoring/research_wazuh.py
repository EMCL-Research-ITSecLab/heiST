"""Forward eligible activity alerts from a local trusted Wazuh manager."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import select
import signal
import stat
import subprocess
import sys
import tempfile
import time

from heist.files import private_directory
from .research_collect import _interrupted, publish_chunk
from .research_enrollment import client
from .research_receiver import _timed_out, parse_json
from .research_storage_db import configuration, connect

LINE_BYTES = 128 * 1024
EVENTS_PER_CHUNK = 100
MAX_SOURCES = 64
FLUSH_SECONDS = 10
AUTH_GROUPS = {'authentication', 'authentication_success', 'authentication_failed', 'invalid_login'}


def activity(raw):
    """Project manager alert fields and discard guest-provided identity fields."""
    try:
        alert = parse_json(raw)
        agent, rule = alert['agent'], alert['rule']
        machine = re.fullmatch(r'Agent_([1-9][0-9]{0,9})', agent['name'])
        identifier = agent['id']
        if (not machine or int(machine[1]) >= 2**31
                or not re.fullmatch(r'[0-9]{1,10}', identifier) or int(identifier) == 0):
            return None
        groups = rule['groups']
        if not isinstance(groups, list) or not all(isinstance(group, str) for group in groups):
            return None
        groups = set(groups)
        data = alert.get('data') or {}
        windows = (data.get('win') or {}).get('eventdata') or {}
        audit = data.get('audit') or {}
        if groups.intersection({'script_block', 'powershell_transcription'}) or windows.get('scriptBlockText'):
            kind = 'powershell'
        elif groups.intersection({'process_creation', 'audit_command'}):
            kind = 'process'
        elif 'command_executed' in groups:
            kind = 'command'
        elif groups.intersection(AUTH_GROUPS):
            kind = 'authentication'
        else:
            return None
        when = datetime.fromisoformat(alert['timestamp'])
        if when.tzinfo is None:
            return None
        when = when.astimezone(timezone.utc)
        description = rule.get('description')
        output = {'at': when.isoformat(), 'kind': kind,
                  'summary': description[:300] if isinstance(description, str) else kind}
        if kind != 'authentication':
            for field in (windows.get('scriptBlockText'), windows.get('commandLine'),
                          data.get('cmd_line'), data.get('command'), audit.get('exe'),
                          windows.get('newProcessName')):
                if isinstance(field, str) and field:
                    output['command'] = field[:2048]
                    break
        return int(machine[1]), identifier, when, output
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        return None


def source(connection, machine, identifier, at, *, closed=False):
    with connection, connection.cursor() as cursor:
        cursor.execute('SELECT * FROM api.research_host_source(%s,%s,%s,%s)',
                       (machine, identifier, at, closed))
        rows = cursor.fetchall()
    return rows[0] if len(rows) == 1 else None


def offer(batches, connection, registration, raw, now):
    item = activity(raw)
    if not item:
        return
    machine, identifier, at, event = item
    if not now - timedelta(seconds=90) <= at <= now:
        return
    scope = source(connection, machine, identifier, at)
    if scope is None or registration(machine) != (identifier, scope[4]):
        return
    key = (machine, identifier, scope)
    if key not in batches and len(batches) >= MAX_SOURCES:
        return
    entries = batches.setdefault(key, [])
    if len(entries) < EVENTS_PER_CHUNK:
        entries.append((at, event))


def flush(batches, connection, spool, ssh_config):
    while batches:
        (machine, identifier, scope), entries = batches.popitem()
        start = min(at for at, _ in entries)
        last = max(at for at, _ in entries)
        if (source(connection, machine, identifier, start, closed=True) != scope
                or source(connection, machine, identifier, last, closed=True) != scope):
            continue
        with tempfile.TemporaryDirectory(prefix='wazuh-', dir=spool) as temporary:
            root = Path(temporary)
            path = root / 'host.jsonl'
            with path.open('xb') as payload:
                for _, event in sorted(entries, key=lambda entry: entry[0]):
                    payload.write(json.dumps(event, ensure_ascii=False, separators=(',', ':')).encode(
                        'utf-8', errors='replace') + b'\n')
            try:
                signal.alarm(90)
                publish_chunk(root, path, ssh_config, 'host-events', machine, scope,
                              start, last + timedelta(microseconds=1), len(entries))
            except (OSError, ValueError, subprocess.SubprocessError):
                print('Research host chunk delivery failed', file=sys.stderr, flush=True)
            finally:
                signal.alarm(0)


def follow(connection, manager, alerts, spool, ssh_config):
    if (not alerts.is_absolute() or alerts.is_symlink() or not stat.S_ISREG(alerts.stat().st_mode)
            or os.access(alerts, os.W_OK)):
        raise ValueError('Use the trusted Wazuh manager log on a read-only mount')
    spool = private_directory(spool)
    batches = {}
    registry = {}
    headers = manager.authentication()
    renew = time.monotonic() + 60

    def registration(machine):
        nonlocal headers, renew
        now = time.monotonic()
        if now >= renew:
            headers = manager.authentication()
            renew = now + 60
            registry.clear()
        if machine not in registry:
            if len(registry) >= MAX_SOURCES * 4:
                registry.clear()
            registry[machine] = manager.registration(machine, headers=headers)
        return registry[machine]

    with subprocess.Popen(['tail', '-n', '0', '-F', '--', str(alerts)], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as reader:
        pending = bytearray()
        dropping = False
        deadline = time.monotonic() + FLUSH_SECONDS
        try:
            while reader.poll() is None:
                if select.select([reader.stdout], [], [], 1)[0]:
                    block = os.read(reader.stdout.fileno(), LINE_BYTES)
                    if not block:
                        break
                    lines = block.split(b'\n')
                    for line in lines[:-1]:
                        if not dropping and len(pending) + len(line) <= LINE_BYTES:
                            offer(batches, connection, registration, bytes(pending) + line,
                                  datetime.now(timezone.utc))
                        pending.clear()
                        dropping = False
                    if not dropping and len(pending) + len(lines[-1]) <= LINE_BYTES:
                        pending.extend(lines[-1])
                    else:
                        pending.clear()
                        dropping = True
                if time.monotonic() >= deadline:
                    flush(batches, connection, spool, ssh_config)
                    deadline = time.monotonic() + FLUSH_SECONDS
        finally:
            reader.terminate()
    raise RuntimeError('Wazuh manager file follower exited')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', type=Path, required=True)
    parser.add_argument('--alerts', type=Path, required=True)
    parser.add_argument('--spool', type=Path, required=True)
    parser.add_argument('--ssh-config', type=Path, required=True)
    args = parser.parse_args(argv)
    signal.signal(signal.SIGTERM, _interrupted)
    signal.signal(signal.SIGALRM, _timed_out)
    try:
        values = configuration(args.environment)
        if values.get('HEIST_TRAINING_CAPTURE_ENABLED') != '1':
            raise PermissionError
        with closing(connect(values)) as connection, closing(client(values)) as manager:
            follow(connection, manager, args.alerts, args.spool, args.ssh_config)
    except InterruptedError:
        return 0
    except Exception:
        print('Research host collection unavailable', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
