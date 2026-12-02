"""Prepare a heiST release manifest, offline wheelhouse, and source-bound artifacts."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ''):
    sys.path.insert(0, str(ROOT))

from heist.files import sha256
from heist.rollout.manifest import git, revision
from heist.runtime_bundle import MAX_BYTES, requirements, wheel_identity
from tools.build.release_remote import ARTIFACTS, installed_source, remote_action
from tools.build.runtime import build as build_runtime

VERSION = r'\d+\.\d+\.\d+(?:-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?'
MIGRATION = r'(\d{4})_[a-z0-9_]+\.sql'


def manifest_path(version):
    if not re.fullmatch(VERSION, version):
        raise ValueError(f'Invalid release version: {version}')
    return Path('releases') / f'{version}.json'


def migration_chain(root):
    paths = sorted((root / 'releases/migrations').glob('*.sql'))
    chain = []
    for number, path in enumerate(paths, 1):
        match = re.fullmatch(MIGRATION, path.name)
        if not match or int(match[1]) != number or path.is_symlink() or not path.is_file():
            raise ValueError(f'Expected a regular migration numbered {number:04d}, found {path.name}')
        chain.append({'id': path.stem, 'path': path.relative_to(root).as_posix(), 'sha256': sha256(path)})
    if not chain:
        raise ValueError('The release requires a migration chain')
    return chain


def prepare(root, version, base_version, baselines):
    path = root / manifest_path(version)
    if path.exists() or path.is_symlink():
        raise ValueError(f'Release manifest already exists: {path}')
    if any(not re.fullmatch(r'[0-9a-f]{40}', value) or revision(root, value) != value for value in baselines):
        raise ValueError('--from-commit must be a fetched full production commit SHA')

    # Read published checksums from Git so local edits cannot rewrite history.
    previous_path = manifest_path(base_version)
    previous = json.loads(git(root, 'show', f'HEAD:{previous_path.as_posix()}'))
    if previous.get('schema') != 3 or previous.get('version') != base_version:
        raise ValueError('The base manifest must be a committed schema-3 release')
    chain = migration_chain(root)
    if chain[:len(previous['migrations'])] != previous['migrations']:
        raise ValueError('A published migration is missing, changed, or out of order')
    manifest = {**previous, 'version': version, 'supported_from': sorted(set(baselines)), 'migrations': chain}

    project = root / 'pyproject.toml'
    source = project.read_text(encoding='utf-8')
    if tomllib.loads(source)['project']['version'] != base_version:
        raise ValueError('Python package version differs from the base release')
    updated, count = re.subn(r'(?m)^(version\s*=\s*")' + re.escape(base_version) + r'("[ \t]*)$',
                             lambda match: match[1] + version + match[2], source)
    if count != 1 or tomllib.loads(updated)['project']['version'] != version:
        raise ValueError('Could not update the Python package version')

    package = root / 'frontend/package.json'
    lockfile = root / 'frontend/package-lock.json'
    frontend = json.loads(package.read_text(encoding='utf-8'))
    lock = json.loads(lockfile.read_text(encoding='utf-8'))
    if any(item.get('version') != base_version for item in (frontend, lock, lock['packages'][''])):
        raise ValueError('Frontend package or lockfile version differs from the base release')
    for item in (frontend, lock, lock['packages']['']):
        item['version'] = version
    with path.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(manifest, indent=2) + '\n')
    project.write_text(updated, encoding='utf-8')
    for file, value in ((package, frontend), (lockfile, lock)):
        file.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return path


def wheel_sources(root, sources):
    pins = requirements((root / 'deploy/web/requirements.txt').read_bytes())
    selected = {}
    total = 0
    for directory in sources:
        # Inspect actual metadata only for filenames matching the committed pins.
        for path in sorted(directory.iterdir()):
            fields = path.name.split('-')
            name = fields[0].lower().replace('_', '-')
            if path.suffix != '.whl' or len(fields) < 5 or pins.get(name) != fields[1]:
                continue
            if path.is_symlink() or not path.is_file():
                raise ValueError(f'Expected a regular wheel file: {path}')
            previous = selected.get(name)
            limit = len(previous[1]) if previous else MAX_BYTES - total
            with path.open('rb') as stream:
                data = stream.read(limit + 1)
            if previous:
                if previous != (path.name, data):
                    raise ValueError(f'Conflicting cached wheels for {name}=={pins[name]}')
                continue
            if len(data) > limit:
                raise ValueError('Runtime wheelhouse exceeds size limit')
            if wheel_identity(path.name, data) != (name, pins[name]):
                raise ValueError(f'Wheel metadata does not match the pinned filename: {path}')
            total += len(data)
            selected[name] = (path.name, data)
    missing = [f'{name}=={pins[name]}' for name in sorted(pins.keys() - selected.keys())]
    if missing:
        raise ValueError('Missing runtime wheels: ' + ', '.join(missing))
    return selected.values()


def wheelhouse(root, sources, output):
    wheels = wheel_sources(root, sources)
    output.mkdir(mode=0o700, parents=True)
    try:
        for name, data in wheels:
            (output / name).write_bytes(data)
    except BaseException:
        shutil.rmtree(output)
        raise


def build(root, version, sources, output):
    if git(root, 'status', '--porcelain').strip():
        raise ValueError('Commit the reviewed release and build from a clean checkout')
    commit = revision(root, 'HEAD')
    path = manifest_path(version)
    manifest = json.loads(git(root, 'show', f'{commit}:{path.as_posix()}'))
    project = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))
    if manifest.get('schema') != 3 or manifest.get('version') != version or project['project']['version'] != version:
        raise ValueError('The committed manifest and Python package must match the requested schema-3 release')
    if manifest['migrations'] != migration_chain(root):
        raise ValueError('The committed manifest must list the complete, ordered migration chain')
    if output.exists() or output.is_symlink() or output.is_relative_to(root):
        raise ValueError('Choose a new release output directory outside the source checkout')

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.heist-release-', dir=output.parent) as stage:
        stage = Path(stage)
        wheelhouse(root, sources, stage / 'wheels')
        build_runtime(root, stage / 'wheels', stage / 'browser-runtime.tar.gz')
        subprocess.run([sys.executable, '-m', 'tools.frontend', '--output', str(stage / 'frontend.tar.gz')],
                       cwd=root, check=True)
        if revision(root, 'HEAD') != commit or git(root, 'status', '--porcelain').strip():
            raise ValueError('Source changed during the release build')
        files = ARTIFACTS
        receipt = {'version': version, 'source_commit': commit, 'manifest': path.as_posix(),
                   'manifest_sha256': sha256(root / path), 'artifacts': {name: sha256(stage / name) for name in files}}
        (stage / 'build.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
        output.mkdir(mode=0o700)
        try:
            for name in [*files, 'build.json']:
                (stage / name).rename(output / name)
        except BaseException:
            shutil.rmtree(output)
            raise


def deploy_ref(root, args):
    source = revision(root, args.ref)
    output = args.output.resolve()
    if output.is_relative_to(root):
        raise ValueError('Choose an output directory outside the source checkout')
    wheels = [path.resolve(strict=True) for path in args.wheel_source]
    installation, baseline = installed_source(args.host, args.remote_python, args.deployment_config)
    if source == baseline:
        raise ValueError('The requested source commit is already installed')
    print(f'Building from {source} for installed baseline {baseline}', flush=True)
    with TemporaryDirectory(prefix='heist-dev-release-') as temporary:
        runner = Path(temporary) / 'source'
        git(root, 'clone', '--quiet', '--shared', '--no-checkout', '--', str(root), str(runner))
        git(runner, 'switch', '--quiet', '--detach', source)
        if subprocess.run(['git', '-C', str(runner), 'cat-file', '-e', baseline + '^{commit}'],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            git(runner, '-c', 'core.sshCommand=ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ForwardAgent=no',
                'fetch', '--no-tags', '--no-write-fetch-head', '--', f'{args.host}:{installation}', baseline)
        parents, title = git(runner, 'show', '-s', '--format=%P%n%s', baseline).decode().splitlines()
        if parents == source and re.fullmatch(r'Prepare \d+\.\d+\.\d+-dev\.\d+ from ' + source, title):
            raise ValueError('The requested source commit is already installed as a dev release')
        project = tomllib.loads((runner / 'pyproject.toml').read_text(encoding='utf-8'))
        base_version = project['project']['version']
        core = base_version.split('-', 1)[0]
        version = f'{core}-dev.{datetime.now(timezone.utc):%Y%m%d%H%M%S}'
        metadata = prepare(runner, version, base_version, [baseline]).relative_to(runner)
        git(runner, 'add', '--', str(metadata), 'pyproject.toml', 'frontend/package.json', 'frontend/package-lock.json')
        git(runner, '-c', 'user.name=heiST Release Builder', '-c', 'user.email=release-builder@localhost',
            'commit', '--quiet', '--no-gpg-sign', '-m', f'Prepare {version} from {source}')
        build(runner, version, wheels, output)
        git(runner, 'branch', 'heist-dev-build', 'HEAD')
        git(runner, 'bundle', 'create', str(output / 'source.bundle'), 'HEAD', 'refs/heads/heist-dev-build')
        print(f'Release files saved to {output}', flush=True)
        remote_action(runner, SimpleNamespace(action='rollout', release_dir=output, host=args.host,
                                              remote_dir=args.remote_dir, remote_python=args.remote_python,
                                              deployment_config=args.deployment_config, apply=not args.plan_only))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    manifest = commands.add_parser('prepare', help='write a new manifest and bump package versions')
    manifest.add_argument('--version', required=True)
    manifest.add_argument('--base-version', required=True)
    manifest.add_argument('--from-commit', action='append', required=True)
    for action in ('wheelhouse', 'build'):
        command = commands.add_parser(action)
        command.add_argument('--wheel-source', type=Path, action='append', required=True,
                             help='Directory of cached wheels. Repeat to combine caches.')
        command.add_argument('--output', type=Path, required=True)
        if action == 'build':
            command.add_argument('--version', required=True)
    for action, help_text in (
            ('copy', 'copy verified bundles and a release runner to the host'),
            ('rollout', 'copy and plan the release over SSH'),
            ('status', 'read the rollout launcher status over SSH')):
        command = commands.add_parser(action, help=help_text)
        command.add_argument('--release-dir', type=Path, required=True, help='Local directory produced by build')
        command.add_argument('--host', default='heist-prod', help='OpenSSH host alias (default: heist-prod)')
        command.add_argument('--remote-dir', help='Release directory on the host (default: /root/heist-VERSION)')
        if action in ('rollout', 'status'):
            command.add_argument('--remote-python', default='/root/heiST/.venv/bin/python')
        if action == 'rollout':
            command.add_argument('--deployment-config', default='/root/heist-deployment.json')
            command.add_argument('--apply', action='store_true', help='Start the production rollout after planning')
    deploy = commands.add_parser('deploy', help='Build and deploy a committed ref against the installed version')
    deploy.add_argument('--ref', default='dev', help='Committed Git ref (default: dev)')
    deploy.add_argument('--wheel-source', type=Path, action='append', required=True)
    deploy.add_argument('--output', type=Path, required=True, help='New directory for the built release and status lookup')
    deploy.add_argument('--host', default='heist-prod')
    deploy.add_argument('--remote-dir')
    deploy.add_argument('--remote-python', default='/root/heiST/.venv/bin/python')
    deploy.add_argument('--deployment-config', default='/root/heist-deployment.json')
    deploy.add_argument('--plan-only', action='store_true', help='Build and stage the release without applying it')
    args = parser.parse_args(argv)
    try:
        if args.action == 'prepare':
            print(prepare(ROOT, args.version, args.base_version, args.from_commit))
        elif args.action == 'wheelhouse':
            wheelhouse(ROOT, args.wheel_source, args.output)
            print(args.output.absolute())
        elif args.action == 'build':
            build(ROOT, args.version, args.wheel_source, args.output.resolve())
            print(args.output.absolute())
        elif args.action == 'deploy':
            deploy_ref(ROOT, args)
        else:
            remote_action(ROOT, args)
    except subprocess.CalledProcessError as error:
        if error.stderr:
            parser.exit(1, error.stderr.decode(errors='replace').rstrip() + '\n')
        parser.exit(1, f'Command exited with status {error.returncode}\n')
    except subprocess.TimeoutExpired:
        parser.exit(1, 'Command timed out. Check remote status before trying again.\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
