"""Private, revisioned installer settings drafts for operator review."""
import argparse
from datetime import datetime, timezone
from io import StringIO
import json
import os
from pathlib import Path
import re
import stat

from dotenv import dotenv_values

from heist.environment import environment_file
from heist.files import maintenance_lock, write_json
from heist.installer.settings_schema import ADVANCED_SECTIONS, DEFAULTS, FIELD_BY_NAME, describe_kind, validate_value

LIMIT = 256 * 1024
MAX_VALUE = 1024


class DraftValidation(ValueError):
    """An invalid browser field or patch."""


class DraftConflict(ValueError):
    """The browser edited a different revision."""


def draft_directory():
    return Path(os.getenv('HEIST_INSTALLER_DRAFT_DIRECTORY', '/var/lib/heist/installer-settings'))


def read_regular(path, *, private=False):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or (private and (info.st_uid != os.geteuid() or info.st_mode & 0o077)):
            raise OSError('Configuration file has invalid ownership or permissions')
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise OSError('Configuration file exceeds its size limit')
    return data.decode('utf-8')


class InstallerDraft:
    def __init__(self, source, directory):
        self.source = Path(source)
        self.directory = Path(directory)
        self.path = self.directory / 'draft.json'

    def baseline(self):
        content = read_regular(self.source)
        return {key: value for key, value in dotenv_values(stream=StringIO(content or ''), interpolate=False).items()
                if value is not None}

    def read(self):
        content = read_regular(self.path, private=True)
        if content is None:
            return {'revision': 0, 'changes': {}}
        value = json.loads(content)
        if (not isinstance(value, dict) or type(value.get('revision')) is not int
                or not isinstance(value.get('changes'), dict)
                or not all(key in FIELD_BY_NAME and isinstance(item, str) for key, item in value['changes'].items())):
            raise OSError('Installer settings draft is invalid')
        return value

    def describe(self, draft=None):
        if draft is None:
            draft = self.read()
        baseline = self.baseline()
        changes = draft['changes']
        sections = []
        for index, section in enumerate(ADVANCED_SECTIONS):
            fields = []
            for field in section.fields:
                value = changes.get(field.name, baseline.get(field.name, '' if field.secret else field.default))
                fields.append({
                    'name': field.name, 'label': field.label, 'description': describe_kind(field),
                    'kind': field.kind, 'required': field.required, 'secret': field.secret,
                    'pending': field.name in changes,
                    'source': 'draft' if field.name in changes else ('installer' if field.name in baseline else 'default'),
                    **({'configured': bool(value)} if field.secret else {'value': value}),
                })
            sections.append({'id': str(index + 1), 'title': section.title, 'fields': fields})
        return {'revision': draft['revision'], 'updated_at': draft.get('updated_at'),
                'updated_by': draft.get('updated_by'), 'sections': sections}

    def save(self, actor, revision, changes):
        if (type(revision) is not int or not 0 <= revision < 2**53
                or not isinstance(changes, dict) or not changes or changes.keys() - FIELD_BY_NAME.keys()):
            raise DraftValidation('Invalid installer settings')
        validated = {}
        for key, value in changes.items():
            field = FIELD_BY_NAME[key]
            if value is None:
                validated[key] = None
                continue
            if (not isinstance(value, str) or len(value.encode("utf-8", errors="surrogatepass")) > MAX_VALUE
                    or any(ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
                raise DraftValidation(f'Invalid value for {key}')
            try:
                validated[key] = validate_value(field, value)
            except ValueError:
                raise DraftValidation(f'Invalid value for {key}') from None

        with maintenance_lock(self.directory):
            draft = self.read()
            if draft['revision'] != revision:
                raise DraftConflict('Installer settings changed. Refresh and try again.')
            updated = {**draft['changes'], **validated}
            draft = {'revision': revision + 1, 'updated_by': actor,
                     'updated_at': datetime.now(timezone.utc).isoformat(),
                     'changes': {key: value for key, value in updated.items() if value is not None}}
            result = self.describe(draft)
            if len(json.dumps(draft, indent=2).encode()) >= LIMIT:
                raise DraftValidation('Installer settings draft exceeds its size limit')
            write_json(self.path, draft)
            return result

    def export(self, output):
        draft = self.read()
        if not draft['revision']:
            raise ValueError('No saved installer settings draft')
        defaults = {key: '' if FIELD_BY_NAME[key].secret else value for key, value in DEFAULTS.items()}
        merged = {**defaults, **self.baseline(), **draft['changes']}
        lines = ['# heiST installer settings draft for operator review.']
        for key, value in merged.items():
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key):
                raise ValueError('Installer configuration contains an unsupported variable name')
            escaped = value.replace('\\', '\\\\').replace('"', '\\"').replace('\r', '\\r').replace('\n', '\\n')
            lines.append(f'{key}="{escaped}"')
        fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write('\n'.join(lines) + '\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New private review file')
    args = parser.parse_args(argv)
    try:
        InstallerDraft(environment_file('installer'), draft_directory()).export(args.output)
    except (OSError, ValueError):
        parser.exit(1, 'Could not export installer settings to the requested new file.\n')
    print('Installer settings draft exported for review.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
