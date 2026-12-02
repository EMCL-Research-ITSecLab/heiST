"""Transfer built releases and invoke the existing heiST rollout over SSH."""
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from heist.files import sha256
from heist.remote import SSH
from heist.rollout.manifest import blob, git, revision
from heist.runtime_bundle import digest

ARTIFACTS = ('frontend.tar.gz', 'browser-runtime.tar.gz')
FILES = (*ARTIFACTS, 'build.json', 'source.bundle')

INSTALLED_SOURCE = r'''
import json
from pathlib import Path
import subprocess
import sys

config = json.loads(Path(sys.argv[1]).read_text())
installation = Path(config['installation']).resolve(strict=True)
commit = subprocess.check_output(['git', '-C', str(installation), 'rev-parse', 'HEAD'], text=True).strip()
print(json.dumps({'installation': str(installation), 'commit': commit}))
'''

PREFLIGHT = r'''
import json
from pathlib import Path
import subprocess
import sys

config, target, *baselines = sys.argv[1:]
path = Path(config)
if not path.is_file():
    sys.exit(f'Deployment config missing on the host: {path}. Pass --deployment-config with the reviewed remote path.')
try:
    value = json.loads(path.read_text())
    installation = Path(value['installation'])
    if value.get('schema') != 1 or not installation.is_absolute():
        raise ValueError('Invalid installation path or deployment schema')
except (OSError, ValueError, KeyError, TypeError) as error:
    sys.exit(f'Cannot load deployment config {path}: {error}')
head = subprocess.check_output(['git', '-C', str(installation), 'rev-parse', 'HEAD'], text=True).strip()
if head == target:
    sys.exit(f'Target {target} is already installed.')
if head not in baselines:
    sys.exit(f'Installed commit {head} is outside the release manifest baselines: {", ".join(baselines)}')
print(f'Rollout baseline: {head}. Deployment config: {path}.')
'''

COPY = r'''
set -eu
umask 077
release=$1
stage=$(mktemp -d -- "${release}.incoming.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
tar -xf - -C "$stage" -- frontend.tar.gz browser-runtime.tar.gz build.json source.bundle SHA256SUMS
(cd "$stage" && sha256sum --strict -c SHA256SUMS)
if [ ! -e "$release" ] && [ ! -L "$release" ]; then
    mv -T --no-clobber -- "$stage" "$release" || test -e "$release"
fi
if [ -d "$stage" ]; then
    if [ -L "$release" ] || ! cmp -s "$stage/build.json" "$release/build.json"; then
        printf 'A different release already exists at %s\n' "$release" >&2
        exit 1
    fi
    (cd "$release" && sha256sum --strict -c SHA256SUMS)
fi
printf 'Release ready at %s\n' "$release"
'''

ROLLOUT = r'''
set -eu
umask 077
release=$1
target=$2
manifest=$3
config=$4
python=$5
action=$6
if [ "$action" = apply ] && [ -e "$release/apply" ]; then
    printf 'An apply was already requested for this release. Inspect status and the rollout journal.\n' >&2
    exit 1
fi
cd "$release"
sha256sum --strict -c SHA256SUMS
run=$(mktemp -d "$release/plan.XXXXXXXX")
git -c init.defaultBranch=heist-release clone --quiet -- "$release/source.bundle" "$run/runner"
cd "$run/runner"
test "$(git rev-parse HEAD)" = "$target"
installation=$("$python" -c 'import sys; from heist.rollout.config import Deployment; print(Deployment.load(sys.argv[1]).installation)' "$config")
if ! git -C "$installation" cat-file -e "$target^{commit}" 2>/dev/null; then
    git -C "$installation" fetch --no-tags --no-write-fetch-head -- "$release/source.bundle" HEAD
fi
"$python" -m heist upgrade plan --config "$config" --target "$target" --manifest "$manifest" \
    --ui-bundle "$release/frontend.tar.gz" --runtime-bundle "$release/browser-runtime.tar.gz" \
    --output "$run/plan.json"
printf 'Plan saved to %s\n' "$run/plan.json"
if [ "$action" = apply ]; then
    mkdir -- "$release/apply"
    nohup "$python" -u -m heist.rollout.launcher --config "$config" --plan "$run/plan.json" \
        --logs "$release/apply/logs" > "$release/apply/nohup.log" 2>&1 < /dev/null &
    printf 'Launcher started with PID %s. Use release status to check the result.\n' "$!"
fi
'''

STATUS = r'''
import json
from pathlib import Path
import sys

apply = Path(sys.argv[1]) / 'apply'
latest = apply / 'logs/latest.json'
if latest.is_file():
    status = Path(json.loads(latest.read_text())['status'])
    if status.is_file():
        print(status.read_text(), end='')
        sys.exit(0)
print(f'No launcher status yet. Inspect {apply / "nohup.log"} if apply was requested.')
'''


def remote_path(value):
    path = PurePosixPath(value)
    if not re.fullmatch(r'/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+', value) or '..' in path.parts or str(path) != value:
        raise ValueError(f'Use a normalized absolute remote path: {value}')
    return value


def read_receipt(release_dir):
    path = release_dir / 'build.json'
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Build receipt missing: {path}')
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError('Invalid release build receipt')
    for key in ('version', 'source_commit', 'manifest', 'manifest_sha256'):
        if not isinstance(value.get(key), str):
            raise ValueError(f'Invalid build receipt field: {key}')
    if not re.fullmatch('[0-9a-f]{40}', value['source_commit']):
        raise ValueError('Invalid release commit in the build receipt')
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?', value['version']):
        raise ValueError('Invalid release version in the build receipt')
    if value['manifest'] != f"releases/{value['version']}.json":
        raise ValueError('Release manifest path differs from the build receipt version')
    hashes = value.get('artifacts')
    if (not isinstance(hashes, dict) or set(hashes) != set(ARTIFACTS)
            or any(not isinstance(item, str) or not re.fullmatch('[0-9a-f]{64}', item) for item in hashes.values())):
        raise ValueError('Invalid artifact checksums in the build receipt')
    return value


def copy_release(root, release_dir, receipt, ssh, destination):
    target = receipt['source_commit']
    if revision(root, target) != target or digest(blob(root, target, receipt['manifest'])) != receipt['manifest_sha256']:
        raise ValueError('Release manifest differs from the committed source')

    with TemporaryDirectory(prefix='heist-transfer-') as temporary:
        stage = Path(temporary)
        for name in ARTIFACTS:
            source = release_dir / name
            if source.is_symlink() or not source.is_file():
                raise ValueError(f'Regular build artifact missing: {source}')
            copied = stage / name
            shutil.copyfile(source, copied)
            if sha256(copied) != receipt['artifacts'][name]:
                raise ValueError(f'Artifact checksum differs: {name}')
        (stage / 'build.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')

        # A private Git ref lets us bundle the built revision even after local HEAD advances.
        bare = stage / 'source.git'
        git(root, 'clone', '--quiet', '--bare', '--shared', '--', str(root), str(bare))
        branch = 'refs/heads/heist-release'
        git(bare, 'update-ref', branch, target)
        git(bare, 'symbolic-ref', 'HEAD', branch)
        git(bare, 'bundle', 'create', str(stage / 'source.bundle'), 'HEAD', branch)
        (stage / 'SHA256SUMS').write_text(''.join(f'{sha256(stage / name)}  {name}\n' for name in FILES), encoding='ascii')
        archive = stage / 'transfer.tar'
        with tarfile.open(archive, 'w') as stream:
            for name in (*FILES, 'SHA256SUMS'):
                stream.add(stage / name, arcname=name, recursive=False)
        with archive.open('rb') as stream:
            ssh.run(['sh', '-c', COPY, 'heist-copy', destination], stdin=stream, stdout=None)


def preflight(root, receipt, ssh, python, config):
    source = blob(root, receipt['source_commit'], receipt['manifest'])
    if digest(source) != receipt['manifest_sha256']:
        raise ValueError('Release manifest differs from the committed source')
    baselines = json.loads(source).get('supported_from')
    if (not isinstance(baselines, list) or not baselines
            or any(not isinstance(item, str) or not re.fullmatch('[0-9a-f]{40}', item) for item in baselines)):
        raise ValueError('Release manifest must declare full baseline commits')
    ssh.run([python, '-c', PREFLIGHT, config, receipt['source_commit'], *baselines],
            stdin=subprocess.DEVNULL, stdout=None, timeout=30)


def installed_source(host, python, config):
    result = SSH(host).run([remote_path(python), '-c', INSTALLED_SOURCE, remote_path(config)],
                           stdin=subprocess.DEVNULL, timeout=30)
    source = json.loads(result.stdout)
    commit = source['commit']
    if not re.fullmatch('[a-f0-9]{40}', commit):
        raise ValueError('The host returned an invalid installed commit')
    return remote_path(source['installation']), commit


def remote_action(root, args):
    receipt = read_receipt(args.release_dir)
    destination = remote_path(args.remote_dir or f"/root/heist-{receipt['version']}")
    ssh = SSH(args.host)
    if args.action == 'status':
        ssh.run([remote_path(args.remote_python), '-c', STATUS, destination], stdout=None, timeout=30)
        return
    source_bundle = args.release_dir / 'source.bundle'
    if source_bundle.is_file() and not source_bundle.is_symlink():
        with TemporaryDirectory(prefix='heist-release-source-') as temporary:
            repository = Path(temporary) / 'source.git'
            git(root, 'clone', '--quiet', '--bare', '--', str(source_bundle.resolve()), str(repository))
            stage_remote(repository, args, receipt, ssh, destination)
        return
    stage_remote(root, args, receipt, ssh, destination)


def stage_remote(root, args, receipt, ssh, destination):
    if args.action == 'rollout':
        config = remote_path(args.deployment_config)
        python = remote_path(args.remote_python)
        preflight(root, receipt, ssh, python, config)
    copy_release(root, args.release_dir, receipt, ssh, destination)
    if args.action == 'rollout':
        ssh.run(['sh', '-c', ROLLOUT, 'heist-rollout', destination, receipt['source_commit'], receipt['manifest'],
                 config, python, 'apply' if args.apply else 'plan'], stdin=subprocess.DEVNULL, stdout=None)
