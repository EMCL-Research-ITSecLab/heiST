"""Render and stage the managed infrastructure dashboards over verified HTTPS."""
import argparse
import json
import re
import sys

TAG = 'heist-managed-infrastructure'
NODE = 'job=~"monitoring-vm|proxmox-node|webserver-node|database-node"'
ROOT = NODE + ',mountpoint="/",fstype!~"tmpfs|overlay"'

DASHBOARDS = (
    ('heist-host-resources', 'heiST Host Resources', (
        ('CPU used', 'percentunit', f'1 - avg by(instance) (rate(node_cpu_seconds_total{{{NODE},mode="idle"}}[5m]))'),
        ('Memory used', 'percentunit', f'1 - node_memory_MemAvailable_bytes{{{NODE}}} / node_memory_MemTotal_bytes{{{NODE}}}'),
        ('Receive traffic', 'Bps', f'rate(node_network_receive_bytes_total{{{NODE},device!="lo"}}[5m])'),
        ('Transmit traffic', 'Bps', f'rate(node_network_transmit_bytes_total{{{NODE},device!="lo"}}[5m])'),
    )),
    ('heist-host-services', 'heiST Services and Scrapes', (
        ('Exporter scrape status', 'none', 'up{job=~"monitoring-vm|proxmox-node|proxmox-pve|apache|webserver-node|database-node|postgres"}'),
        ('Failed systemd units', 'none', f'sum by(instance) (node_systemd_unit_state{{{NODE},state="failed"}})'),
        ('Scrape duration', 's', 'scrape_duration_seconds{job=~"monitoring-vm|proxmox-node|proxmox-pve|apache|webserver-node|database-node|postgres"}'),
    )),
    ('heist-host-storage', 'heiST Infrastructure Storage', (
        ('Root filesystem free', 'bytes', f'node_filesystem_avail_bytes{{{ROOT}}}'),
        ('Root filesystem used', 'percentunit', f'1 - node_filesystem_avail_bytes{{{ROOT}}} / node_filesystem_size_bytes{{{ROOT}}}'),
        ('Proxmox storage used', 'percentunit', 'pve_disk_usage_bytes{job="proxmox-pve",id=~"storage/.*"} / pve_disk_size_bytes{job="proxmox-pve",id=~"storage/.*"}'),
    )),
)


def dashboards(datasource_uid):
    if not isinstance(datasource_uid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', datasource_uid):
        raise ValueError('Invalid Prometheus datasource UID')
    datasource = {'type': 'prometheus', 'uid': datasource_uid}
    for uid, title, definitions in DASHBOARDS:
        panels = []
        for index, (name, unit, query) in enumerate(definitions):
            panels.append({
                'id': index + 1, 'title': name, 'type': 'timeseries', 'datasource': datasource,
                'gridPos': {'x': (index % 2) * 12, 'y': (index // 2) * 8, 'w': 12, 'h': 8},
                'targets': [{'refId': 'A', 'expr': query, 'datasource': datasource}],
                'fieldConfig': {'defaults': {'unit': unit, 'custom': {'spanNulls': False}}},
            })
        yield {'uid': uid, 'title': title, 'tags': [TAG], 'schemaVersion': 39,
               'time': {'from': 'now-6h', 'to': 'now'}, 'panels': panels}


def stage(client, datasource_uid):
    """Idempotently stage only the dashboard UIDs we own. Never delete here."""
    for definition in dashboards(datasource_uid):
        response = client.session.get(
            client.origin + '/api/dashboards/uid/' + definition['uid'],
            verify=client.certificate, allow_redirects=False, timeout=(3, 5))
        with response:
            if response.status_code == 200:
                existing = response.json()['dashboard']
                if TAG not in existing.get('tags', []):
                    raise ValueError('Refusing to overwrite an unmanaged dashboard')
            elif response.status_code != 404:
                raise RuntimeError('Grafana dashboard ownership could not be verified')
        response = client.session.post(
            client.origin + '/api/dashboards/db',
            json={'dashboard': definition, 'overwrite': True},
            verify=client.certificate, allow_redirects=False, timeout=(3, 10))
        with response:
            if response.status_code not in (200, 201) or response.json().get('uid') != definition['uid']:
                raise RuntimeError('Grafana did not confirm the requested dashboard')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--datasource-uid', required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--environment')
    args = parser.parse_args(argv)
    definitions = list(dashboards(args.datasource_uid))
    if not args.apply:
        json.dump(definitions, sys.stdout, indent=2)
        print()
        return 0
    if not args.environment:
        parser.error('--apply requires --environment')
    from dotenv import dotenv_values
    from heist.monitoring.pipeline import HTTPS
    settings = {key: value for key, value in dotenv_values(args.environment).items() if value is not None}
    client = HTTPS(settings, 'GRAFANA', 3000)
    try:
        source = client.get('/api/datasources/uid/' + args.datasource_uid)
        if source.get('type') != 'prometheus' or source.get('uid') != args.datasource_uid:
            raise ValueError('Grafana did not confirm the Prometheus datasource')
        stage(client, args.datasource_uid)
    finally:
        client.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
