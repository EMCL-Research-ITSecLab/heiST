"""Private archive inspection and recent verified activity endpoints."""
import json
import os
import re
import select
import subprocess
import time

from flask import current_app, request

from heist.monitoring.research_inspect import packet_filter

from .context import rate_limit, repository, require_admin, require_user
from .errors import ApiError
from .research_download import _stop, storage_command
from .validation import choice, positive_id

MAX_RESPONSE = 2 * 1024**2


def _read(config, values):
    process = storage_command(config, 'heist-research-inspect')
    try:
        with process.stdin as header:
            header.write(json.dumps(values).encode() + b'\n')
        output = bytearray()
        deadline = time.monotonic() + 24
        while len(output) <= MAX_RESPONSE:
            timeout = max(0, deadline - time.monotonic())
            if not select.select([process.stdout], [], [], timeout)[0]:
                raise TimeoutError
            chunk = os.read(process.stdout.fileno(), min(65536, MAX_RESPONSE + 1 - len(output)))
            if not chunk:
                break
            output.extend(chunk)
        if len(output) > MAX_RESPONSE or process.wait(timeout=2):
            raise ValueError
        page = json.loads(output)
        if page == {'denied': True}:
            raise ApiError('Recording not found', 404)
        if (not isinstance(page, dict) or set(page) != {'kind', 'rows', 'next_offset'}
                or page['kind'] not in ('packets', 'host-events')
                or not isinstance(page['rows'], list) or len(page['rows']) > 100):
            raise ValueError
        return page
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        raise ApiError('Research storage unavailable', 503) from None
    finally:
        _stop(process)


def _identifier(value):
    if not re.fullmatch('[a-f0-9]{64}', value):
        raise ApiError('Invalid recording chunk', 400)
    return value


def inspection(identifier, *, live, chunk=None):
    actor = require_admin() if live else require_user()
    config = current_app.config['RESEARCH_INSPECT_SSH_CONFIG']
    if not config or (not live and not current_app.config['RESEARCH_CATALOG_ENABLED']):
        raise ApiError('Recording inspection unavailable', 404)
    if request.headers.get('Sec-Fetch-Site') == 'cross-site':
        raise ApiError('Request origin is not permitted', 403)
    subject = positive_id(identifier, 'inspection identifier')
    rate_limit('research-inspect', str(actor['id']), 100)
    repo = repository()
    attempt = repo.scalar('research_inspection_attempt', actor['id'], subject, live)
    if attempt is None:
        raise ApiError('Recording not found', 404)
    if chunk is None:
        kind = choice(request.args.get('kind', 'packets'), ('packets', 'host-events'), 'stream')
        before = request.args.get('before')
        receipts = repo.call('web_research_inspection_chunks', actor['id'], subject, live, kind,
                             _identifier(before) if before is not None else None)
        page = [{**item, 'source_id': str(item['source_id']), 'records': str(item['records']),
                 'dropped': None if item['dropped'] is None else str(item['dropped'])}
                for item in receipts[:20]]
        return {'success': True, 'data': {'chunks': page,
                'next_before': page[-1]['chunk_id'] if len(receipts) > 20 else None}}
    offset = request.args.get('offset', '0')
    if not re.fullmatch('[0-9]{1,10}', offset) or int(offset) >= 2**31 - 100:
        raise ApiError('Invalid page offset', 400)
    filters = {name: request.args[name] for name in ('address', 'protocol', 'port') if name in request.args}
    try:
        packet_filter(filters)
    except ValueError:
        raise ApiError('Use a valid protocol, IP address or port', 400) from None
    page = _read(config, {'actor_id': actor['id'], 'subject_id': subject, 'live': live,
                          'chunk': _identifier(chunk), 'offset': int(offset), 'filter': filters})
    if repo.scalar('research_inspection_attempt', actor['id'], subject, live) != attempt:
        raise ApiError('Recording not found', 404)
    return {'success': True, 'data': page}
