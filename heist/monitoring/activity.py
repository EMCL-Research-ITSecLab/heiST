"""Read-only, bounded event projection for administrators, never raw log export."""
from datetime import datetime, timedelta, timezone
import json
import re

import requests

from .pipeline import HTTPS


def _event_counts(buckets):
    counts = {key: buckets[key]['doc_count'] for key in ('commands', 'processes')}
    if any(type(value) is not int or not 0 <= value < 2**53 for value in counts.values()):
        raise ValueError('Invalid event counts')
    return counts


def _timeline(buckets, start, end):
    if not isinstance(buckets, list) or len(buckets) > 16:
        raise ValueError('Invalid activity timeline')
    first = start.replace(second=0, microsecond=0)
    last = end.replace(second=0, microsecond=0)
    samples = []
    previous = None
    for bucket in buckets:
        millis = bucket['key']
        if type(millis) is not int or millis % 60000:
            raise ValueError('Invalid activity minute')
        time = datetime.fromtimestamp(millis / 1000, timezone.utc)
        if not (first <= time <= last) or (previous is not None and time <= previous):
            raise ValueError('Activity minute outside query scope')
        samples.append({'at': time.isoformat(), **_event_counts(bucket['types']['buckets'])})
        previous = time
    return samples


def read(settings, machine_ids=None, *, assignment_start=None, client_factory=HTTPS, now=None):
    now = now or datetime.now(timezone.utc)
    start = now-timedelta(minutes=15)
    if assignment_start is not None:
        if assignment_start.tzinfo is None:
            raise ValueError('Assignment timestamp must include a timezone')
        start = min(now, max(start, assignment_start))
    result = {'status': 'not configured', 'checked_at': now.isoformat(), 'since': start.isoformat(),
              'events': [], 'counts': {}, 'timeline': [], 'has_more': False, 'coverage': 'unverified'}
    if machine_ids is not None and (len(machine_ids) > 20 or any(type(i) is not int or not 0 < i < 2**31 for i in machine_ids)):
        raise ValueError('Invalid machine scope')
    if not settings.get('ACTIVITY_INDEXER_USER') or not settings.get('ACTIVITY_INDEXER_PASSWORD'):
        return result
    if machine_ids == [] or start == now:
        return {**result, 'status': 'ready', 'counts': {'commands': 0, 'processes': 0}}
    filters = [{'range': {'timestamp': {'gte': start.isoformat(), 'lte': now.isoformat()}}},
               {'terms': {'rule.groups': ['command_executed', 'process_creation']}}]
    filters.append({'terms': {'agent.name': ['Agent_'+str(i) for i in machine_ids]}} if machine_ids is not None
                   else {'regexp': {'agent.name': 'Agent_[0-9]+'}})
    fields = ['timestamp', 'agent.name', 'rule.id', 'rule.groups', 'rule.description',
              'data.cmd_line', 'data.command', 'data.win.eventdata.commandLine',
              'data.win.eventdata.scriptBlockText', 'data.win.eventdata.newProcessName']
    types = {'filters': {'filters': {
        'commands': {'term': {'rule.groups': 'command_executed'}},
        'processes': {'term': {'rule.groups': 'process_creation'}}}}}
    query = {'size': 26, 'timeout': '3s', 'track_total_hits': False, '_source': fields,
             'sort': [{'timestamp': 'desc'}], 'query': {'bool': {'filter': filters}},
             'aggs': {'types': types, 'timeline': {
                 'date_histogram': {'field': 'timestamp', 'fixed_interval': '1m',
                                    'min_doc_count': 1},
                 'aggs': {'types': types}}}}
    client = None
    try:
        client = client_factory(settings, 'ACTIVITY_INDEXER', 9200)
        body = client.get('/wazuh-alerts-*/_search', params={'source': json.dumps(query), 'source_content_type': 'application/json'})
        if body.get('timed_out') is not False or body.get('_shards', {}).get('failed') != 0:
            raise ValueError('Incomplete event search')
        hits = body['hits']['hits']
        if not isinstance(hits, list) or len(hits) > 26:
            raise ValueError('Invalid event page')
        aggregations = body['aggregations']
        counts = _event_counts(aggregations['types']['buckets'])
        timeline = _timeline(aggregations['timeline']['buckets'], start, now)
        if any(sum(sample[key] for sample in timeline) != value for key, value in counts.items()):
            raise ValueError('Activity timeline does not match event counts')
        events = []
        for hit in hits[:25]:
            item = hit['_source']
            agent = item['agent']['name']
            if not isinstance(agent, str) or not re.fullmatch(r'Agent_[1-9][0-9]{0,9}', agent):
                raise ValueError('Unexpected agent')
            machine = int(agent.removeprefix('Agent_'))
            if machine_ids is not None and machine not in machine_ids:
                raise ValueError('Event outside instance scope')
            at = datetime.fromisoformat(item['timestamp'].replace('Z', '+00:00'))
            if at.tzinfo is None or not start <= at <= now:
                raise ValueError('Event outside time window')
            groups = item['rule']['groups']
            if not isinstance(groups, list) or not set(groups).intersection(('command_executed', 'process_creation')):
                raise ValueError('Unexpected event type')
            data = item.get('data', {})
            windows = data.get('win', {}).get('eventdata', {})
            command = next((v for v in (data.get('cmd_line'), data.get('command'), windows.get('commandLine'),
                           windows.get('scriptBlockText'), windows.get('newProcessName')) if isinstance(v, str) and v), '')
            description = item['rule'].get('description', '')
            if not isinstance(description, str):
                raise ValueError('Invalid description')
            events.append({'machine_id': machine, 'timestamp': at.isoformat(),
                           'kind': 'command' if 'command_executed' in groups else 'process',
                           'description': description[:300], 'command': command[:2048], 'truncated': len(command) > 2048})
        return {**result, 'status': 'ready', 'counts': counts, 'timeline': timeline,
                'events': events, 'has_more': len(hits) > 25}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, requests.RequestException):
        return {**result, 'status': 'unavailable'}
    finally:
        if client is not None:
            client.close()
