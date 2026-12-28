"""Configure the Grafana Prometheus source and install heiST host dashboards."""
import argparse
import os
from pathlib import Path
import subprocess
import time

import requests

from heist.environment import load_installer_env
from heist.monitoring.grafana.hosts import stage, verify_source
from heist.monitoring.pipeline import HTTPS
from heist.remote import SSH

SOURCE = 'Prometheus'


def _request(client, method, path, **kwargs):
    return client.session.request(
        method, client.origin + path, verify=client.certificate,
        allow_redirects=False, timeout=(3, 10), **kwargs,
    )


def configure(client, prometheus_port):
    client.get('/api/user')
    with _request(client, 'GET', '/api/datasources/name/' + SOURCE) as response:
        if response.status_code == 200:
            source = response.json()
        elif response.status_code == 404:
            source = None
        else:
            raise RuntimeError('Grafana datasource lookup failed')
    if source is None:
        with _request(
            client, 'POST', '/api/datasources',
            json={'name': SOURCE, 'type': 'prometheus', 'access': 'proxy',
                  'url': 'http://127.0.0.1:' + str(prometheus_port),
                  'jsonData': {'timeInterval': '15s'}},
        ) as response:
            if response.status_code not in (200, 201):
                raise RuntimeError('Grafana could not create the Prometheus datasource')
            source = response.json()['datasource']
    uid = verify_source(client, source['uid'])
    stage(client, uid)
    return uid


def _install(ssh, destination, content, *, owner='root', group='root', mode='0644'):
    ssh.run([
        'sudo', '-n', 'sh', '-ec',
        'temp=$(mktemp); trap \'rm -f "$temp"\' EXIT; cat > "$temp"; '
        'install -o "$1" -g "$2" -m "$3" -- "$temp" "$4"',
        'sh', owner, group, mode, destination,
    ], input=content)


def bootstrap(client, settings):
    """Enable HTTPS on a fresh VM over trusted SSH and rotate the initial login."""
    if client.session.auth[0] != 'admin' or client.session.auth[1] == 'admin':
        raise ValueError('Fresh Grafana requires the admin account and a new password')
    local_certs = Path(settings.get('SSL_TLS_CERTS_DIR', '/root/heiST/heist/installer/certs'))
    fullchain = (local_certs / 'fullchain.pem').read_bytes()
    key = (local_certs / 'privkey.pem').read_bytes()
    if not fullchain or not key:
        raise ValueError('Grafana TLS files are empty')

    ssh = SSH(settings['MONITORING_HOST'], settings.get('MONITORING_VM_USER', 'ubuntu'), timeout=45)
    certs = '/etc/grafana/heist-tls'
    drop_in = '/etc/systemd/system/grafana-server.service.d'
    port = int(settings.get('GRAFANA_PORT', '3000'))
    ssh.run(['sudo', '-n', 'install', '-d', '-o', 'root', '-g', 'grafana', '-m', '0750', certs])
    ssh.run(['sudo', '-n', 'install', '-d', '-m', '0755', drop_in])
    _install(ssh, f'{certs}/fullchain.pem', fullchain, group='grafana', mode='0640')
    _install(ssh, f'{certs}/privkey.pem', key, group='grafana', mode='0640')
    _install(ssh, f'{drop_in}/heist-tls.conf', (
        '[Service]\nEnvironment=GF_SERVER_PROTOCOL=https\n'
        f'Environment=GF_SERVER_HTTP_PORT={port}\n'
        f'Environment=GF_SERVER_CERT_FILE={certs}/fullchain.pem\n'
        f'Environment=GF_SERVER_CERT_KEY={certs}/privkey.pem\n'
        'Environment=GF_AUTH_ANONYMOUS_ENABLED=false\n'
    ).encode())
    ssh.run(['sudo', '-n', 'systemctl', 'daemon-reload'])
    ssh.run(['sudo', '-n', 'systemctl', 'restart', 'grafana-server'])
    for _ in range(10):
        try:
            with _request(client, 'GET', '/api/user') as response:
                if response.status_code == 200:
                    return
                if response.status_code == 401:
                    break
        except requests.ConnectionError:
            pass
        time.sleep(2)
    else:
        raise RuntimeError('Grafana HTTPS did not become ready')
    password = client.session.auth[1]
    with _request(
        client, 'PUT', '/api/user/password', auth=('admin', 'admin'),
        json={'oldPassword': 'admin', 'newPassword': password, 'confirmNew': password},
    ) as response:
        if response.status_code != 200:
            raise RuntimeError('Grafana did not accept the initial password change')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootstrap', action='store_true', help='Install TLS on a fresh Grafana VM')
    parser.add_argument('-d', '--debug', action='store_true', help='Show the exception type on failure')
    args = parser.parse_args(argv)
    load_installer_env(Path(__file__).with_name('.env'))
    try:
        port = int(os.environ.get('PROMETHEUS_PORT', '9090'))
        if not 1 <= port <= 65535:
            raise ValueError('Invalid Prometheus port')
        client = HTTPS(os.environ, 'GRAFANA', 3000)
        try:
            if args.bootstrap:
                bootstrap(client, os.environ)
            uid = configure(client, port)
        finally:
            client.close()
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.SubprocessError, requests.RequestException) as error:
        if args.debug:
            print('Grafana configuration failed (' + type(error).__name__ + ')')
        parser.exit(1, 'Grafana configuration could not be completed. Check SSH trust, TLS, credentials and dashboard ownership.\n')
    print('Installed heiST infrastructure dashboards using Prometheus datasource ' + uid)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
