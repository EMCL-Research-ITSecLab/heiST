"""Update existing Grafana dashboards over verified HTTPS."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote

import requests

from heist.environment import load_installer_env
from heist.infrastructure.tls import PinnedCertificateAdapter


load_installer_env()
GRAFANA_URL = f"https://{os.getenv('MONITORING_HOST', '10.0.0.103')}:{os.getenv('GRAFANA_PORT', '3000')}"
ADMIN_USER = os.getenv('GRAFANA_USER', 'admin')
ADMIN_PASS = os.getenv('GRAFANA_PASSWORD')
MONITORING_FILES = Path(os.getenv('MONITORING_FILES_DIR', '/root/heiST/heist/monitoring'))
CONFIG = Path(os.getenv('GRAFANA_FILES_SETUP_DIR', str(MONITORING_FILES / 'grafana'))) / 'config'
WAZUH_FILE = 'wazuh_dashboard.json'
SYSTEMD_FILE = 'systemd_dashboard.json'
CLICKHOUSE_FILES = (
    'clickhouse_dashboard_vpn.json',
    'clickhouse_dashboard_dmz.json',
    'clickhouse_dashboard_backend.json',
    'clickhouse_dashboard_vpn_zeek.json',
)


class UpdateError(RuntimeError):
    """An operator-facing error containing no credentials or HTTP response body."""


class VerifiedSession(requests.Session):
    def request(self, method, url, **kwargs):
        verification = kwargs.get('verify', self.verify)
        if verification is not True and not (
            isinstance(verification, str) and Path(verification).is_absolute()
            and '..' not in Path(verification).parts
        ):
            raise ValueError('Grafana HTTPS certificate verification is required')
        kwargs['verify'] = verification
        kwargs.setdefault('timeout', (3, 10))
        kwargs['allow_redirects'] = False
        return super().request(method, url, **kwargs)


def get_session():
    if not ADMIN_USER or not ADMIN_PASS:
        raise UpdateError('Configure Grafana credentials before provisioning dashboards')
    session = VerifiedSession()
    session.trust_env = False
    session.auth = (ADMIN_USER, ADMIN_PASS)
    session.verify = os.getenv('GRAFANA_CA_FILE') or True
    if pinned := os.getenv('GRAFANA_PINNED_CERTIFICATE_FILE'):
        session.mount(GRAFANA_URL + '/', PinnedCertificateAdapter(pinned))
        session.verify = pinned
    return session


def response_json(response, *, statuses=(200,)):
    if response.status_code not in statuses:
        raise UpdateError(f'Grafana request failed (HTTP {response.status_code})')
    try:
        return response.json()
    except ValueError:
        raise UpdateError('Grafana returned invalid JSON') from None


def list_dashboards(session):
    records = response_json(session.get(f'{GRAFANA_URL}/api/search', params={'type': 'dash-db'}))
    if not isinstance(records, list) or any(
        not isinstance(item, dict) or not valid_uid(item.get('uid')) or not isinstance(item.get('title'), str)
        for item in records
    ):
        raise UpdateError('Grafana returned an invalid dashboard inventory')
    return records


def list_datasources(session):
    records = response_json(session.get(f'{GRAFANA_URL}/api/datasources'))
    if not isinstance(records, list) or any(
        not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ('name', 'type', 'uid'))
        for item in records
    ):
        raise UpdateError('Grafana returned an invalid data-source inventory')
    for item in records:
        print(f"{item['name']} (type {item['type']}, UID {item['uid']})")


def datasource_uid(session, name):
    url = f'{GRAFANA_URL}/api/datasources/name/{quote(name, safe="")}'
    response = session.get(url)
    if response.status_code == 404:
        raise UpdateError(f'Grafana data source {name} is missing')
    data = response_json(response)
    if not isinstance(data, dict) or not valid_uid(data.get('uid')):
        raise UpdateError(f'Grafana data source {name} has no valid UID')
    return data['uid']


def valid_uid(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[A-Za-z0-9_-]{1,40}', value))


def get_dashboard(session, uid):
    response = session.get(f'{GRAFANA_URL}/api/dashboards/uid/{uid}')
    if response.status_code == 404:
        return None
    data = response_json(response)
    if not isinstance(data, dict) or not isinstance(data.get('dashboard'), dict):
        raise UpdateError('Grafana returned an invalid dashboard')
    dashboard, meta = data['dashboard'], data.get('meta', {})
    if (
        dashboard.get('uid') != uid or type(dashboard.get('id')) is not int
        or type(dashboard.get('version')) is not int or not isinstance(meta, dict)
    ):
        raise UpdateError('Grafana returned an invalid dashboard identity')
    return data


def find_dashboard(session, selector, *, allow_uid):
    if allow_uid and valid_uid(selector):
        data = get_dashboard(session, selector)
        if data is not None:
            return data
    matches = [item for item in list_dashboards(session) if item['title'].casefold() == selector.casefold()]
    if len(matches) > 1:
        raise UpdateError('Several dashboards have that title. Select a dashboard by UID.')
    if not matches:
        return None
    existing = get_dashboard(session, matches[0]['uid'])
    if existing is None:
        raise UpdateError('The selected Grafana dashboard disappeared during the update')
    return existing


def load_dashboard(filepath, replacements=None):
    try:
        content = Path(filepath).read_text(encoding='utf-8')
        for placeholder, uid in (replacements or {}).items():
            # The export already quotes placeholders. Escape only the inserted text.
            content = content.replace(placeholder, json.dumps(uid, ensure_ascii=False)[1:-1])
        data = json.loads(content)
    except (OSError, ValueError):
        raise UpdateError(f'Unable to read dashboard JSON from {filepath}') from None
    dashboard = data.get('dashboard', data) if isinstance(data, dict) else None
    if not isinstance(dashboard, dict) or not isinstance(dashboard.get('title'), str) or not dashboard['title'].strip():
        raise UpdateError(f'Dashboard JSON has no title in {filepath}')
    return dashboard


def save_dashboard(session, dashboard, existing=None):
    dashboard = {key: value for key, value in dashboard.items() if key not in ('id', 'uid', 'version')}
    payload = {'dashboard': dashboard, 'overwrite': False, 'message': 'Updated via heiST'}
    if existing is not None:
        saved = existing['dashboard']
        dashboard.update(id=saved['id'], uid=saved['uid'], version=saved['version'])
        meta = existing.get('meta', {})
        if meta.get('folderUid'):
            payload['folderUid'] = meta['folderUid']
        elif meta.get('folderId'):
            payload['folderId'] = meta['folderId']

    result = response_json(session.post(f'{GRAFANA_URL}/api/dashboards/db', json=payload), statuses=(200, 201))
    if (
        not isinstance(result, dict) or result.get('status') != 'success'
        or not valid_uid(result.get('uid')) or (existing is not None and result['uid'] != dashboard['uid'])
    ):
        raise UpdateError('Grafana did not confirm the dashboard update')
    print(f"Updated {dashboard['title']} (UID {result['uid']})")


def update_templates(session, files, source, variable, uid=None, *, debug=False):
    uid = uid or datasource_uid(session, source)
    replacements = {'${' + variable + '}': uid, '$' + variable: uid}
    if debug:
        print(f'Using data source UID {uid} for {source}')
    dashboards = [load_dashboard(CONFIG / name, replacements) for name in files]
    existing = [find_dashboard(session, dashboard['title'], allow_uid=False) for dashboard in dashboards]
    for dashboard, current in zip(dashboards, existing, strict=True):
        save_dashboard(session, dashboard, current)


def update_specific(session, selector, filepath, uid=None, placeholder=None):
    dashboard = load_dashboard(filepath, {placeholder: uid} if placeholder else None)
    save_dashboard(session, dashboard, find_dashboard(session, selector, allow_uid=True))


def interactive_mode(session, *, debug):
    dashboards = list_dashboards(session)
    print('\nAvailable dashboards')
    for index, dashboard in enumerate(dashboards, 1):
        print(f"{index}. {dashboard['title']} (UID {dashboard['uid']})")
    print('\n1. Update ClickHouse dashboards\n2. Update Wazuh dashboard\n'
          '3. Update Systemd Services dashboard\n4. Update a dashboard from JSON\n'
          '5. List data sources\n6. Exit')
    choice = input('Select option: ').strip()
    if choice == '1':
        update_templates(session, CLICKHOUSE_FILES, 'ClickHouse', 'DS_CLICKHOUSE', debug=debug)
    elif choice == '2':
        update_templates(session, (WAZUH_FILE,), 'Wazuh-2', 'DS_WAZUH-2', debug=debug)
    elif choice == '3':
        update_templates(session, (SYSTEMD_FILE,), 'Prometheus', 'DS_PROMETHEUS', debug=debug)
    elif choice == '4':
        try:
            index = int(input('Dashboard number: ')) - 1
        except ValueError:
            raise UpdateError('Choose a listed dashboard number') from None
        if not 0 <= index < len(dashboards):
            raise UpdateError('Choose a listed dashboard number')
        update_specific(session, dashboards[index]['uid'], input('Dashboard JSON path: ').strip())
    elif choice == '5':
        list_datasources(session)
    elif choice != '6':
        raise UpdateError('Choose a listed option')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Update Grafana dashboards')
    parser.add_argument('-d', '--debug', action='store_true', help='Display the selected data-source UID')
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('-i', '--interactive', action='store_true')
    actions.add_argument('--clickhouse', action='store_true', help='Update the legacy ClickHouse dashboards')
    actions.add_argument('--wazuh', action='store_true', help='Update the legacy Wazuh dashboard')
    actions.add_argument('--repair-wazuh-source', action='store_true',
                         help='Repair the Wazuh data source and dashboard after taking a Grafana recovery backup')
    actions.add_argument('--systemd', action='store_true', help='Update the Systemd Services dashboard')
    actions.add_argument('--list', action='store_true', help='List dashboards')
    actions.add_argument('--list-datasources', action='store_true', help='List data sources')
    actions.add_argument('--dashboard', help='Dashboard UID or title to update from --file')
    parser.add_argument('--file', type=Path, help='Path to dashboard JSON')
    parser.add_argument('--datasource-uid', help='Data-source UID to use')
    parser.add_argument('--datasource-placeholder', help='Placeholder in a custom dashboard export')
    args = parser.parse_args(argv)
    if bool(args.dashboard) != bool(args.file):
        parser.error('--dashboard and --file must be used together')
    if args.datasource_uid and not valid_uid(args.datasource_uid):
        parser.error('--datasource-uid must be a valid Grafana UID')
    if args.datasource_placeholder and not (args.dashboard and args.datasource_uid):
        parser.error('--datasource-placeholder requires --dashboard and --datasource-uid')
    if not any((args.interactive, args.clickhouse, args.wazuh, args.repair_wazuh_source, args.systemd,
                args.list, args.list_datasources, args.dashboard)):
        parser.print_help()
        return 0

    try:
        with get_session() as session:
            health = response_json(session.get(f'{GRAFANA_URL}/api/health'))
            if not isinstance(health, dict) or health.get('database') != 'ok':
                raise UpdateError('Grafana database health check failed')
            if args.interactive:
                interactive_mode(session, debug=args.debug)
            elif args.list:
                for dashboard in list_dashboards(session):
                    print(f"{dashboard['title']} (UID {dashboard['uid']}, folder {dashboard.get('folderTitle', 'General')})")
            elif args.list_datasources:
                list_datasources(session)
            elif args.clickhouse:
                update_templates(session, CLICKHOUSE_FILES, 'ClickHouse', 'DS_CLICKHOUSE', args.datasource_uid, debug=args.debug)
            elif args.repair_wazuh_source:
                from heist.monitoring.grafana.datasources import update_wazuh
                try:
                    uid = update_wazuh(session, GRAFANA_URL, os.environ)
                    update_templates(session, (WAZUH_FILE,), 'Wazuh-2', 'DS_WAZUH-2', uid, debug=args.debug)
                except (OSError, ValueError, KeyError, RuntimeError, requests.RequestException):
                    raise UpdateError('Wazuh source repair failed. Check Grafana and its recovery backup.') from None
            elif args.wazuh:
                update_templates(session, (WAZUH_FILE,), 'Wazuh-2', 'DS_WAZUH-2', args.datasource_uid, debug=args.debug)
            elif args.systemd:
                update_templates(session, (SYSTEMD_FILE,), 'Prometheus', 'DS_PROMETHEUS', args.datasource_uid, debug=args.debug)
            else:
                update_specific(session, args.dashboard, args.file, args.datasource_uid, args.datasource_placeholder)
    except (UpdateError, OSError, ValueError, EOFError) as error:
        # Only UpdateError messages are formatted for operators.
        print(str(error) if isinstance(error, UpdateError) else 'Unable to complete the Grafana request', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
