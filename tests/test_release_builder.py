import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools.build.release import migration_chain, prepare, wheelhouse


class ReleaseBuilderTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, body):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], text=True).strip()

    def test_prepare_preserves_published_chain_and_updates_all_versions(self):
        old, new = '0.4.0-rc.5', '0.4.0-rc.6'
        self.write('releases/migrations/0001_base.sql', 'SELECT 1;')
        self.write(f'releases/{old}.json', json.dumps({'schema': 3, 'version': old, 'migrations': migration_chain(self.root)}))
        self.write('pyproject.toml', f'[project]\nversion = "{old}"\n')
        self.write('frontend/package.json', json.dumps({'version': old}))
        self.write('frontend/package-lock.json', json.dumps({'version': old, 'packages': {'': {'version': old}}}))
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'Base release')
        source = self.git('rev-parse', 'HEAD')

        self.write('releases/migrations/0003_skipped.sql', 'SELECT 3;')
        with self.assertRaisesRegex(ValueError, 'numbered 0002'):
            prepare(self.root, new, old, [source])
        (self.root / 'releases/migrations/0003_skipped.sql').unlink()
        self.write('releases/migrations/0001_base.sql', 'SELECT 9;')
        with self.assertRaisesRegex(ValueError, 'published migration'):
            prepare(self.root, new, old, [source])

        self.write('releases/migrations/0001_base.sql', 'SELECT 1;')
        self.write('releases/migrations/0002_pending.sql', 'SELECT 2;')
        target = prepare(self.root, new, old, [source])
        manifest = json.loads(target.read_text())
        self.assertEqual(manifest['supported_from'], [source])
        self.assertEqual([item['id'] for item in manifest['migrations']], ['0001_base', '0002_pending'])
        self.assertIn(f'version = "{new}"', (self.root / 'pyproject.toml').read_text())
        self.assertEqual(json.loads((self.root / 'frontend/package.json').read_text())['version'], new)
        self.assertEqual(json.loads((self.root / 'frontend/package-lock.json').read_text())['packages']['']['version'], new)

    def make_wheel(self, directory, name, version, *, extra=''):
        path = self.root / directory / f'{name}-{version}-py3-none-any.whl'
        path.parent.mkdir(exist_ok=True)
        with ZipFile(path, 'w') as archive:
            archive.writestr(f'{name}-{version}.dist-info/METADATA', f'Name: {name}\nVersion: {version}\n{extra}')
        return path

    def test_wheelhouse_filters_extras_and_rejects_missing_and_conflicting_pins(self):
        self.write('deploy/web/requirements.txt', 'gunicorn==26.2.0\npip==24.0\n')
        gunicorn = self.make_wheel('first', 'gunicorn', '26.2.0')
        self.make_wheel('first', 'pip', '26.0')
        self.make_wheel('first', 'extra', '1.0')
        output = self.root / 'output'
        with self.assertRaisesRegex(ValueError, 'Missing runtime wheels: pip==24.0'):
            wheelhouse(self.root, [gunicorn.parent], output)
        self.assertFalse(output.exists())

        pip = self.make_wheel('second', 'pip', '24.0')
        conflicting = self.make_wheel('second', 'gunicorn', '26.2.0', extra='Summary: Different bytes\n')
        with self.assertRaisesRegex(ValueError, 'Conflicting cached wheels for gunicorn'):
            wheelhouse(self.root, [gunicorn.parent, pip.parent], output)
        self.assertFalse(output.exists())

        conflicting.unlink()
        wheelhouse(self.root, [gunicorn.parent, pip.parent], output)
        self.assertEqual({path.name for path in output.iterdir()}, {pip.name, gunicorn.name})
        with self.assertRaises(FileExistsError):
            wheelhouse(self.root, [gunicorn.parent, pip.parent], output)
