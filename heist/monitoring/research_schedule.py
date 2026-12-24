"""Schedule research packet samples for authorized active networks on the capture node."""
import argparse
from contextlib import closing
from pathlib import Path
import signal
import subprocess
import sys
import time

from .research_storage_db import configuration, connect


def active_networks(connection):
    with connection, connection.cursor() as cursor:
        cursor.execute('SELECT source_id FROM api.research_collect_active_networks()')
        return [source for (source,) in cursor.fetchall()]


def schedule(discover, start, stopping, *, workers):
    running = {}
    last_started = {}
    try:
        while not stopping():
            active = discover()
            running = {source: job for source, job in running.items() if job.poll() is None}
            last_started = {source: last_started[source] for source in active if source in last_started}
            now = time.monotonic()
            ready = [source for source in active if source not in running and
                     (source not in last_started or now - last_started[source] >= 15)]
            ready.sort(key=lambda source: last_started.get(source, 0))
            for source in ready[:max(0, workers-len(running))]:
                running[source] = start(source)
                last_started[source] = now
            time.sleep(2)
    finally:
        for job in running.values():
            if job.poll() is None:
                job.terminate()
        deadline = time.monotonic() + 5
        for job in running.values():
            try:
                job.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                job.kill()
                job.wait()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', type=Path, required=True)
    parser.add_argument('--spool', type=Path, required=True)
    parser.add_argument('--ssh-config', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=4, choices=range(1, 17), metavar='1–16')
    args = parser.parse_args(argv)
    stopping = False

    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    def start(source):
        return subprocess.Popen(
            [sys.executable, '-m', 'heist.monitoring.research_collect', '--kind', 'packets',
             '--source', str(source), '--environment', str(args.environment),
             '--spool', str(args.spool), '--ssh-config', str(args.ssh_config)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        )

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        values = configuration(args.environment)
        if values.get('HEIST_TRAINING_CAPTURE_ENABLED') != '1':
            raise PermissionError('Scheduling disabled')
        with closing(connect(values)) as connection:
            schedule(lambda: active_networks(connection), start, lambda: stopping, workers=args.workers)
    except Exception:
        print('Research packet scheduling unavailable', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
