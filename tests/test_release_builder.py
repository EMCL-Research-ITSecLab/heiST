import json
from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools.build import release
from tools.build.release import deploy_ref, migration_chain, prepare, wheelhouse
from tools.build.release_remote import ARTIFACTS, PREFLIGHT, copy_release, read_receipt, remote_action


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

    def test_deploy_builds_committed_dev_with_an_immutable_manifest_for_current_host(self):
        version = '0.4.0-rc.7'
        self.write('releases/migrations/0001_base.sql', 'SELECT 1;')
        self.write(f'releases/{version}.json', json.dumps({'schema': 3, 'version': version, 'migrations': migration_chain(self.root)}))
        self.write('pyproject.toml', f'[project]\nversion = "{version}"\n')
        self.write('frontend/package.json', json.dumps({'version': version}))
        self.write('frontend/package-lock.json', json.dumps({'version': version, 'packages': {'': {'version': version}}}))
        self.git('init', '-q', '-b', 'dev')
        self.git('add', '.')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'Installed baseline')
        baseline = self.git('rev-parse', 'HEAD')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-qm', 'Dev change')
        dev = self.git('rev-parse', 'HEAD')
        with TemporaryDirectory() as temporary:
            args = SimpleNamespace(ref='dev', output=Path(temporary) / 'output', wheel_source=[self.root],
                                   host='heist-prod', remote_python='/usr/bin/python3', plan_only=False,
                                   deployment_config='/root/heist-deployment.json', remote_dir=None)
            def inspect_build(runner, candidate, wheels, output):
                manifest = json.loads((runner / f'releases/{candidate}.json').read_text())
                self.assertEqual(manifest['supported_from'], [baseline])
                self.assertEqual(subprocess.check_output(['git', '-C', str(runner), 'rev-parse', 'HEAD^'],
                                                        text=True).strip(), dev)
                self.assertEqual(subprocess.check_output(['git', '-C', str(runner), 'status', '--porcelain']), b'')
                output.mkdir()
            with patch('tools.build.release.installed_source', return_value=('/root/heiST', baseline)), \
                 patch('tools.build.release.build', side_effect=inspect_build) as build_release, \
                 patch('tools.build.release.remote_action') as remote:
                deploy_ref(self.root, args)
                build_release.assert_called_once()
                self.assertTrue(remote.call_args.args[1].apply)
                self.assertTrue((args.output / 'source.bundle').is_file())
            recorded = subprocess.check_output(['git', 'bundle', 'list-heads', str(args.output / 'source.bundle')],
                                               text=True).splitlines()[0].split()[0]
            with patch('tools.build.release_remote.read_receipt', return_value={'version': version, 'source_commit': recorded}), \
                 patch('tools.build.release_remote.stage_remote') as stage:
                def inspect_repository(repository, options, receipt, ssh, destination):
                    self.assertEqual(subprocess.check_output(['git', '-C', str(repository), 'rev-parse', recorded + '^'],
                                                            text=True).strip(), dev)
                stage.side_effect = inspect_repository
                remote_action(self.root, SimpleNamespace(action='rollout', release_dir=args.output, host=args.host, remote_dir=None))
                stage.assert_called_once()
        self.assertEqual(self.git('rev-parse', 'dev'), dev)
        self.assertEqual(self.git('status', '--porcelain'), '')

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

    def build_fixture(self):
        version = '0.4.0-rc.7'
        self.write('releases/migrations/0001_base.sql', 'SELECT 1;')
        self.write(f'releases/{version}.json', json.dumps({'schema': 3, 'version': version,
                                                         'migrations': migration_chain(self.root)}))
        self.write('pyproject.toml', f'[project]\nversion = "{version}"\n')
        self.write('deploy/web/requirements.txt', 'gunicorn==26.2.0\npip==24.0\n')
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'Fixture release')
        self.make_wheel('wheel-cache', 'pip', '24.0')
        return version, self.make_wheel('wheel-cache', 'gunicorn', '26.2.0')

    def test_build_receipt_binds_promoted_outputs_to_commit_manifest_and_wheel(self):
        version, wheel = self.build_fixture()
        self.write('.git/info/exclude', 'wheel-cache/\n')
        payloads = {name: name.encode() * 2 for name in ARTIFACTS}
        real_run = subprocess.run
        def runtime(root, wheels, output):
            self.assertEqual(root, self.root)
            self.assertEqual((wheels / wheel.name).read_bytes(), wheel.read_bytes())
            self.assertTrue((wheels / 'pip-24.0-py3-none-any.whl').is_file())
            output.write_bytes(payloads[output.name])

        def frontend(argv, **kwargs):
            self.assertEqual(kwargs, {'cwd': self.root, 'check': True})
            self.assertEqual(argv[1:4], ['-m', 'tools.frontend', '--output'])
            path = Path(argv[-1])
            path.write_bytes(payloads[path.name])

        with TemporaryDirectory() as destination:
            output = Path(destination) / 'published'
            with patch.object(release, 'build_runtime', side_effect=runtime), patch.object(release.subprocess, 'run', side_effect=frontend) as run:
                # The Git helper also uses subprocess.run. Delegate those local Git calls.
                def run_boundary(argv, **kwargs):
                    if argv[0] == 'git':
                        return real_run(argv, **kwargs)
                    return frontend(argv, **kwargs)
                run.side_effect = run_boundary
                release.build(self.root, version, [wheel.parent], output)
                self.assertTrue(any(entry.args[0][1:3] == ['-m', 'tools.frontend'] for entry in run.call_args_list))
            receipt = read_receipt(output)
            self.assertEqual(receipt['source_commit'], self.git('rev-parse', 'HEAD'))
            self.assertEqual(receipt['manifest_sha256'], sha256((self.root / receipt['manifest']).read_bytes()).hexdigest())
            self.assertEqual(receipt['artifacts'], {name: sha256(value).hexdigest() for name, value in payloads.items()})
            self.assertEqual({path.name for path in output.iterdir()}, {*ARTIFACTS, 'build.json'})
            self.assertEqual(output.stat().st_mode & 0o777, 0o700)

    def test_builder_refuses_dirty_source_and_artifacts_inside_checkout(self):
        version, wheel = self.build_fixture()
        self.write('.git/info/exclude', 'wheel-cache/\n')
        with self.assertRaisesRegex(ValueError, 'outside the source checkout'):
            release.build(self.root, version, [wheel.parent], self.root / 'out')
        self.write('untracked', 'fixture change')
        with self.assertRaisesRegex(ValueError, 'clean checkout'):
            release.build(self.root, version, [wheel.parent], self.root / 'out')

    def test_builder_cleans_stage_if_runtime_or_promotion_fails(self):
        version, wheel = self.build_fixture()
        self.write('.git/info/exclude', 'wheel-cache/\n')
        real_run = subprocess.run
        def runtime(root, wheels, output):
            output.write_bytes(b'fixture-runtime')

        def run_boundary(argv, **kwargs):
            if argv[0] == 'git':
                return real_run(argv, **kwargs)
            Path(argv[-1]).write_bytes(b'fixture-ui')

        for failure, context in (
            ('fixture build error', patch.object(release, 'build_runtime', side_effect=OSError('fixture build error'))),
            ('fixture rename error', patch.object(Path, 'rename', side_effect=OSError('fixture rename error'))),
        ):
            with self.subTest(failure=failure), TemporaryDirectory() as destination:
                output = Path(destination) / 'published'
                with (
                    patch.object(release, 'build_runtime', side_effect=runtime),
                    patch.object(release.subprocess, 'run', side_effect=run_boundary),
                    context,
                    self.assertRaisesRegex(OSError, failure),
                ):
                    release.build(self.root, version, [wheel.parent], output)
                self.assertFalse(output.exists())
                self.assertEqual(list(Path(destination).iterdir()), [])

    def test_wheelhouse_refuses_symlinks_and_oversize_inputs(self):
        self.write('deploy/web/requirements.txt', 'gunicorn==26.2.0\npip==24.0\n')
        wheel = self.make_wheel('cache', 'gunicorn', '26.2.0')
        folder = self.root / 'other'
        folder.mkdir()
        (folder / wheel.name).symlink_to(wheel)
        with self.assertRaisesRegex(ValueError, 'regular wheel file'):
            release.wheel_sources(self.root, [folder])
        with patch.object(release, 'MAX_BYTES', 10), self.assertRaisesRegex(ValueError, 'exceeds size limit'):
            release.wheel_sources(self.root, [wheel.parent])

    def test_copy_bundles_recorded_commit_and_rejects_damaged_artifacts(self):
        version = '0.4.0-rc.6'
        manifest = f'releases/{version}.json'
        self.write(f'source/{manifest}', '{}')
        source = self.root / 'source'

        def git(*args):
            return subprocess.check_output(['git', '-C', str(source), *args], text=True).strip()

        git('init', '-q')
        git('add', '.')
        git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'Built release')
        target = git('rev-parse', 'HEAD')
        git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-qm', 'Later change')
        for name in ARTIFACTS:
            self.write(f'build/{name}', name)
        self.write('build/build.json', json.dumps({'version': version, 'source_commit': target, 'manifest': manifest,
                   'manifest_sha256': sha256(b'{}').hexdigest(), 'artifacts': {name: sha256(name.encode()).hexdigest()
                                                                           for name in ARTIFACTS}}))
        output = self.root / 'build'
        receipt = read_receipt(output)
        destination = self.root / 'remote'
        with patch('tools.build.release_remote.SSH') as transport:
            transport.return_value.run.side_effect = lambda command, **options: subprocess.run(
                command, stdin=options['stdin'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            copy_release(source, output, receipt, transport.return_value, str(destination))
            copy_release(source, output, receipt, transport.return_value, str(destination))
            runner = self.root / 'runner'
            subprocess.run(['git', 'clone', '-q', str(destination / 'source.bundle'), str(runner)], check=True)
            head = subprocess.check_output(['git', '-C', str(runner), 'rev-parse', 'HEAD'], text=True).strip()
            self.assertEqual(head, target)
            self.write(f'build/{ARTIFACTS[0]}', 'damaged')
            with self.assertRaisesRegex(ValueError, 'Artifact checksum differs'):
                copy_release(source, output, receipt, transport.return_value, str(destination))
            self.assertEqual(transport.return_value.run.call_count, 2)

    def test_rollout_requires_explicit_apply(self):
        from argparse import Namespace

        args = Namespace(action='rollout', release_dir=self.root, remote_dir=None, host='heist-prod',
                         remote_python='/usr/bin/python3', deployment_config='/root/deployment.json', apply=False)
        receipt = {'version': '0.4.0-rc.6', 'manifest': 'releases/0.4.0-rc.6.json', 'source_commit': 'a' * 40}
        with patch('tools.build.release_remote.read_receipt', return_value=receipt), \
                patch('tools.build.release_remote.copy_release'), patch('tools.build.release_remote.preflight'), \
                patch('tools.build.release_remote.SSH') as transport:
            remote_action(self.root, args)
            self.assertEqual(transport.return_value.run.call_args.args[0][-1], 'plan')
            args.apply = True
            remote_action(self.root, args)
            self.assertEqual(transport.return_value.run.call_args.args[0][-1], 'apply')

    def test_remote_preflight_reports_missing_config_and_undeclared_baseline(self):
        import sys

        config = self.root / 'deployment.json'
        command = [sys.executable, '-c', PREFLIGHT, str(config), 'a' * 40, 'b' * 40]
        missing = subprocess.run(command, capture_output=True, text=True)
        self.assertIn('Pass --deployment-config', missing.stderr)
        self.assertNotEqual(missing.returncode, 0)
        self.git('init', '-q')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-qm', 'Installed baseline')
        config.write_text(json.dumps({'schema': 1, 'installation': str(self.root)}))
        wrong = subprocess.run(command, capture_output=True, text=True)
        self.assertIn('outside the release manifest baselines', wrong.stderr)
        self.assertNotEqual(wrong.returncode, 0)
        declared = subprocess.run([*command[:-1], self.git('rev-parse', 'HEAD')], capture_output=True, text=True)
        self.assertEqual(declared.returncode, 0, declared.stderr)
