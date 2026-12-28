"""Render the ClickHouse settings in heiST's Vector TOML files."""
import argparse
import json
import os
from pathlib import Path
import re
import ssl
import tomllib

from heist.environment import load_installer_env
from heist.files import write_file
from heist.monitoring.utils.script_helper import log_error, log_info


def validate_ca_file(path):
    if not path.is_absolute() or not path.is_file():
        raise ValueError('Vector requires an absolute path to a ClickHouse CA file')
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cafile=path)
    except OSError:
        raise ValueError('Unable to load the ClickHouse CA certificate for Vector') from None


def render(content, ca_path, username, password):
    """Update only the managed sink and verify that the rest of the TOML is intact."""
    expected = tomllib.loads(content)
    sink = expected.get('sinks', {}).get('clickhouse')
    if sink is None:
        return None

    for section, values in (
        ('auth', {'user': username, 'password': password}),
        ('tls', {'ca_file': str(ca_path)}),
    ):
        heading = re.compile(r'^\[sinks\.clickhouse\.' + section + r'\][ \t]*(?:#.*)?$', re.MULTILINE)
        match = heading.search(content)
        if not match or not values.keys() <= sink.get(section, {}).keys():
            raise ValueError(f'Incomplete ClickHouse {section} table')
        head, tail = content[:match.end()], content[match.end():]
        next_table = re.search(r'^\s*\[', tail, re.MULTILINE)
        end = next_table.start() if next_table else len(tail)
        body, rest = tail[:end], tail[end:]
        for key, value in values.items():
            literal = json.dumps(value, ensure_ascii=False).replace('\x7f', r'\u007f')
            assignment = re.compile(r'^([ \t]*' + key + r'[ \t]*=[ \t]*)".*?"([ \t]*(?:#.*)?)$', re.MULTILINE)
            body = assignment.sub(lambda item: item[1] + literal + item[2], body, count=1)
        sink[section].update(values)
        content = head + body + rest

    if tomllib.loads(content) != expected:
        raise ValueError('Unsupported layout in ClickHouse sink configuration')
    return content


def process_directory(config_dir, ca_path, username, password, *, source=None):
    """Validate all managed templates before replacing the installed files."""
    config_dir, ca_path = Path(config_dir), Path(ca_path)
    source = Path(source) if source is not None else config_dir
    validate_ca_file(ca_path)
    if not username or not password:
        raise ValueError('Configure ClickHouse credentials before installing Vector configuration')
    if not source.is_dir() or source.is_symlink() or config_dir.is_symlink():
        raise ValueError('Require regular Vector configuration directories')

    pending = {}
    for path in sorted(source.rglob('*.toml')):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Expected a regular Vector configuration file at {path}')
        try:
            content = render(path.read_text(encoding='utf-8'), ca_path, username, password)
        except (ValueError, AttributeError):
            raise ValueError(f'Invalid ClickHouse sink configuration in {path.name}') from None
        if content is not None:
            relative = path.relative_to(source)
            destination = config_dir / relative
            if destination.is_symlink() or any((config_dir / parent).is_symlink() for parent in relative.parents):
                raise ValueError(f'Expected a regular Vector destination at {destination}')
            pending[destination] = content
    if not pending:
        raise ValueError('No ClickHouse Vector configuration files found')

    for destination, content in pending.items():
        destination.parent.mkdir(parents=True, exist_ok=True)
        write_file(destination, content)
    return len(pending)


def main(argv=None):
    load_installer_env()
    parser = argparse.ArgumentParser(description='Configure the ClickHouse sink in Vector TOML files')
    parser.add_argument('-d', '--debug', action='store_true', help='Display the configuration paths')
    parser.add_argument('--source', type=Path, help='Directory of templates to install')
    args = parser.parse_args(argv)
    config_dir = Path(os.getenv('VECTOR_DIR', '/etc/vector')) / 'config'
    ca_path = Path(os.getenv('SSL_TLS_CERTS_DIR', '/root/heiST/heist/installer/certs')) / 'fullchain.pem'
    if args.debug:
        log_info(f'Configuration directory {config_dir}, CA file {ca_path}')
    try:
        count = process_directory(config_dir, ca_path, os.getenv('CLICKHOUSE_USER', 'default'),
                                  os.getenv('CLICKHOUSE_PASSWORD'), source=args.source)
    except (OSError, ValueError) as error:
        log_error(str(error))
        return 1
    log_info(f'Configured {count} Vector files')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
