"""Render, install and verify the heiST infrastructure dashboards."""
import argparse
from dataclasses import dataclass
import json
import re
import sys

TAG = 'heist-managed-infrastructure'
NODE_JOBS = ('monitoring-vm', 'proxmox-node', 'webserver-node', 'database-node')
SCRAPE_JOBS = (*NODE_JOBS, 'proxmox-pve', 'apache', 'postgres')
NODES = 'job=~"' + '|'.join(NODE_JOBS) + '"'
HOST = NODES + ',instance=~"${host:regex}"'
FILESYSTEMS = HOST + ',fstype!~"autofs|devtmpfs|overlay|proc|squashfs|sysfs|tmpfs|ramfs",device!=""'
LINKS = HOST + ',device!~"lo|tap.*|veth.*|fwbr.*|fwln.*|fwpr.*"'
EXPORTERS = 'job=~"' + '|'.join(SCRAPE_JOBS) + '"'
# An absent job gets its own state. A failed scrape already has an up=0 sample.
SCRAPE_STATUS = f'up{{{EXPORTERS}}}' + ''.join(
    f' or on(job) (2 * absent(up{{job="{job}"}}))' for job in SCRAPE_JOBS
)
INSTANCE = '{{instance}}'
JOB = '{{job}} · {{instance}}'


@dataclass(frozen=True)
class Panel:
    title: str
    unit: str
    query: str
    legend: str
    description: str
    kind: str = 'timeseries'


DASHBOARDS = (
    ('heist-host-resources', 'heiST Host Resources', (
        Panel('CPU used', 'percentunit',
              f'clamp_max(1 - avg by(instance) (rate(node_cpu_seconds_total{{{HOST},mode="idle"}}[$__rate_interval])), 1)',
              INSTANCE, 'Share of host CPU time spent outside idle.'),
        Panel('Memory used', 'percentunit',
              f'1 - node_memory_MemAvailable_bytes{{{HOST}}} / node_memory_MemTotal_bytes{{{HOST}}}',
              INSTANCE, 'Memory unavailable to new workloads, excluding reclaimable memory.'),
        Panel('Load average per CPU', 'none',
              f'node_load5{{{HOST}}} / on(job,instance) count by(job,instance) (node_cpu_seconds_total{{{HOST},mode="idle"}})',
              INSTANCE, 'Five-minute Linux load divided by the number of logical CPUs.'),
        Panel('Swap used', 'bytes',
              f'node_memory_SwapTotal_bytes{{{HOST}}} - node_memory_SwapFree_bytes{{{HOST}}}',
              INSTANCE, 'Allocated swap on each host.'),
        Panel('Interface receive rate', 'Bps',
              f'rate(node_network_receive_bytes_total{{{LINKS}}}[$__rate_interval])',
              '{{instance}} · {{device}}', 'Host interface counters. Bridge and member rates can overlap.'),
        Panel('Interface transmit rate', 'Bps',
              f'rate(node_network_transmit_bytes_total{{{LINKS}}}[$__rate_interval])',
              '{{instance}} · {{device}}', 'Host interface counters. Bridge and member rates can overlap.'),
    )),
    ('heist-host-services', 'heiST Services and Scrapes', (
        Panel('Current exporter status', 'none', SCRAPE_STATUS, JOB,
              'A missing series means Prometheus has no current sample for that configured job.', 'stat'),
        Panel('Exporter availability', 'none', SCRAPE_STATUS, JOB,
              'Prometheus scrape state over the selected time range.', 'state-timeline'),
        Panel('Scrape duration', 's', f'scrape_duration_seconds{{{EXPORTERS}}}', JOB,
              'Time spent collecting samples from each exporter.'),
        Panel('Samples per scrape', 'short', f'scrape_samples_scraped{{{EXPORTERS}}}', JOB,
              'Number of samples reported by each scrape target.'),
        Panel('Failed systemd units', 'short',
              f'sum by(instance) (node_systemd_unit_state{{{NODES},state="failed"}})',
              INSTANCE, 'Shown for hosts with an active systemd collector. Missing series indicate unavailable data.'),
        Panel('Current failed units', 'none',
              f'node_systemd_unit_state{{{NODES},state="failed"}} == 1',
              '{{instance}} · {{name}}', 'Only failed units from hosts that report systemd metrics.', 'stat'),
    )),
    ('heist-host-storage', 'heiST Infrastructure Storage', (
        Panel('Filesystem space used', 'percentunit',
              f'1 - node_filesystem_avail_bytes{{{FILESYSTEMS}}} / (node_filesystem_size_bytes{{{FILESYSTEMS}}} > 0)',
              '{{instance}} · {{mountpoint}}', 'Space unavailable to unprivileged processes on persistent mounts.'),
        Panel('Filesystem space available', 'bytes', f'node_filesystem_avail_bytes{{{FILESYSTEMS}}}',
              '{{instance}} · {{mountpoint}}', 'Capacity available to unprivileged processes on persistent mounts.'),
        Panel('Inodes used', 'percentunit',
              f'1 - node_filesystem_files_free{{{FILESYSTEMS}}} / (node_filesystem_files{{{FILESYSTEMS}}} > 0)',
              '{{instance}} · {{mountpoint}}', 'Filesystems that report a positive inode capacity.'),
        Panel('Proxmox storage used', 'percentunit',
              'pve_disk_usage_bytes{job="proxmox-pve",id=~"storage/.*"} / (pve_disk_size_bytes{job="proxmox-pve",id=~"storage/.*"} > 0)',
              '{{id}}', 'Storage pools reported by the Proxmox API, independent of the host filter.'),
    )),
)

STATES = {
    '0': {'text': 'Down', 'color': 'red'},
    '1': {'text': 'Up', 'color': 'green'},
    '2': {'text': 'Missing', 'color': 'orange'},
}


def _uid(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', value):
        raise ValueError('Invalid Grafana UID')
    return value


def _panel(index, definition, source):
    status = definition.query == SCRAPE_STATUS
    grid = {
        1: {'x': 0, 'y': 0, 'w': 24, 'h': 5},
        2: {'x': 0, 'y': 5, 'w': 24, 'h': 10},
    }[index] if status else {'x': ((index - 1) % 2) * 12, 'y': ((index - 1) // 2) * 8,
                           'w': 12, 'h': 8}
    defaults = {'unit': definition.unit, 'noValue': 'No data'}
    if status:
        defaults['mappings'] = [{'type': 'value', 'options': STATES}]
    if definition.kind == 'timeseries':
        defaults['custom'] = {'spanNulls': False, 'showPoints': 'never'}
    if definition.unit == 'percentunit':
        defaults.update(min=0, max=1)
    instant = definition.kind == 'stat'
    return {
        'id': index, 'title': definition.title, 'description': definition.description,
        'type': definition.kind, 'datasource': source, 'gridPos': grid,
        'targets': [{'refId': 'A', 'expr': definition.query, 'datasource': source,
                     'legendFormat': definition.legend, 'instant': instant, 'range': not instant}],
        'fieldConfig': {'defaults': defaults, 'overrides': []},
        'options': {'textMode': 'value_and_name' if status else 'name',
                    'colorMode': 'value', 'graphMode': 'none'} if instant else {},
    }


def dashboards(datasource_uid):
    source = {'type': 'prometheus', 'uid': _uid(datasource_uid)}
    all_hosts = {'text': 'All', 'value': '$__all'}
    for uid, title, definitions in DASHBOARDS:
        panels = [_panel(index, panel, source) for index, panel in enumerate(definitions, 1)]
        filtered = any(HOST in definition.query for definition in definitions)
        if not filtered:
            for index, panel in enumerate(panels[2:]):
                panel['gridPos']['y'] = 15 + (index // 2) * 8
        yield {
            'uid': uid, 'title': title, 'tags': [TAG], 'schemaVersion': 39, 'timezone': 'browser',
            'time': {'from': 'now-6h', 'to': 'now'}, 'refresh': '1m',
            'links': [{'type': 'dashboards', 'title': 'heiST infrastructure', 'tags': [TAG],
                       'asDropdown': True, 'includeVars': filtered, 'keepTime': True}],
            'templating': {'list': [{
                'name': 'host', 'label': 'Host', 'type': 'query', 'datasource': source,
                'query': f'label_values(up{{{NODES}}}, instance)', 'refresh': 1, 'sort': 1,
                'multi': True, 'includeAll': True, 'current': all_hosts,
            }] if filtered else []},
            'panels': panels,
        }


def stage(client, datasource_uid):
    """Preflight ownership of every UID, then save with Grafana version checks."""
    writes = []
    for definition in dashboards(datasource_uid):
        uid = definition['uid']
        payload = {'dashboard': definition, 'overwrite': False,
                   'message': 'Install heiST infrastructure dashboards'}
        with client.session.get(
            client.origin + '/api/dashboards/uid/' + uid,
            verify=client.certificate, allow_redirects=False, timeout=(3, 5),
        ) as response:
            if response.status_code == 200:
                current = response.json()
                existing = current['dashboard']
                if existing.get('uid') != uid or TAG not in existing.get('tags', []):
                    raise ValueError('Refusing to overwrite an unmanaged dashboard')
                definition.update(id=existing['id'], version=existing['version'])
                meta = current['meta']
                if meta.get('folderUid'):
                    payload['folderUid'] = meta['folderUid']
            elif response.status_code != 404:
                raise RuntimeError('Grafana dashboard ownership could not be verified')
        writes.append(payload)

    for payload in writes:
        with client.session.post(
            client.origin + '/api/dashboards/db', json=payload,
            verify=client.certificate, allow_redirects=False, timeout=(3, 10),
        ) as response:
            if response.status_code not in (200, 201) or response.json().get('uid') != payload['dashboard']['uid']:
                raise RuntimeError('Grafana did not save the requested dashboard')


def verify_source(client, datasource_uid):
    uid = _uid(datasource_uid)
    source = client.get('/api/datasources/uid/' + uid)
    if source.get('type') != 'prometheus' or source.get('uid') != uid:
        raise ValueError('Grafana did not confirm the Prometheus datasource')
    return uid


def verify_queries(client, datasource_uid):
    """Check core host series through Grafana's configured Prometheus data source."""
    endpoint = '/api/datasources/proxy/uid/' + _uid(datasource_uid) + '/api/v1/query'
    for expression, expected in (
        (f'min by(job) (up{{{EXPORTERS}}})', SCRAPE_JOBS),
        (f'count by(job) (node_cpu_seconds_total{{{NODES},mode="idle"}})', NODE_JOBS),
        (f'count by(job) (node_memory_MemAvailable_bytes{{{NODES}}})', NODE_JOBS),
        (f'count by(job) (node_filesystem_avail_bytes{{{NODES},mountpoint="/"}})', NODE_JOBS),
    ):
        result = client.get(endpoint, params={'query': expression, 'timeout': '3s'})
        data = result.get('data', {})
        if result.get('status') != 'success' or data.get('resultType') != 'vector':
            raise RuntimeError('Grafana did not return Prometheus samples')
        jobs = {sample['metric']['job'] for sample in data['result'] if float(sample['value'][1]) > 0}
        missing = sorted(set(expected) - jobs)
        if missing:
            raise RuntimeError('Missing or down Prometheus jobs: ' + ', '.join(missing))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--datasource-uid', required=True, type=_uid)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--environment')
    args = parser.parse_args(argv)
    if not (args.apply or args.verify):
        json.dump(list(dashboards(args.datasource_uid)), sys.stdout, indent=2)
        print()
        return 0
    if not args.environment:
        parser.error('--apply and --verify require --environment')
    from dotenv import dotenv_values
    from heist.monitoring.pipeline import HTTPS
    settings = dotenv_values(args.environment)
    client = HTTPS(settings, 'GRAFANA', 3000)
    try:
        verify_source(client, args.datasource_uid)
        if args.apply:
            stage(client, args.datasource_uid)
        if args.verify:
            verify_queries(client, args.datasource_uid)
    finally:
        client.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
