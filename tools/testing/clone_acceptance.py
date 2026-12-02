"""Run the release's precommit recovery rehearsal from an isolated pilot."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile


def revision(repository):
    return subprocess.check_output(['git', '-C', str(repository), 'rev-parse', 'HEAD'], text=True).strip()


def select_checkpoint(state, baseline, identifier=None):
    transactions = state / 'transactions'
    if identifier and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', identifier):
        raise ValueError('Use a checkpoint transaction ID')
    journals = ([(transactions / identifier) / 'transaction.json'] if identifier
                else sorted(transactions.glob('*/transaction.json')))
    matches = []
    for path in journals:
        if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
            continue
        data = json.loads(path.read_text())
        if (data.get('phase') == 'COMPLETE' and data.get('checkpoint_ready') is True
                and not data.get('failures') and data.get('plan', {}).get('source') == baseline
                and {'web', 'database', 'monitoring'} <= set(data.get('snapshots', {}))):
            matches.append(path.parent)
    if not matches:
        raise RuntimeError(f'No complete baseline checkpoint for {baseline} in {transactions}')
    if len(matches) > 1:
        raise RuntimeError('Select a baseline checkpoint with --checkpoint: ' + ', '.join(p.name for p in matches))
    return matches[0]


def run_precommit(release, python, checkpoint=None, *, check_only=False):
    if (socket.gethostname().split('.')[0] != 'heist-pilot' or os.geteuid() != 0
            or not Path('/root/pilot-cloud-init-ready').is_file()):
        raise RuntimeError('Run clone acceptance only on the verified disposable heist-pilot')
    proof_path = Path('/root/pilot-offline-verified.json')
    if proof_path.is_symlink() or proof_path.stat().st_uid != 0 or proof_path.stat().st_mode & 0o077:
        raise RuntimeError('Require a private root-owned pilot isolation proof')
    proof = json.loads(proof_path.read_text())
    if (proof.get('passed') is not True or proof.get('host_verified_qemu_restrict') is not True
            or proof.get('boot_id') != Path('/proc/sys/kernel/random/boot_id').read_text().strip()):
        raise RuntimeError('Verify the isolation of the current pilot boot first')
    if (not release.is_absolute() or release.resolve() != release or release.stat().st_uid != 0
            or release.stat().st_mode & 0o077):
        raise ValueError('Use an absolute private release directory on the pilot')
    if not python.is_absolute():
        raise ValueError('Use the absolute path to the Python interpreter on the pilot')

    config_path = release / 'pilot-deployment.json'
    if not config_path.is_file():
        raise RuntimeError(f'Stage the isolated clone deployment configuration at {config_path}')
    if config_path.is_symlink() or config_path.stat().st_uid != 0 or config_path.stat().st_mode & 0o077:
        raise RuntimeError('Require a private root-owned pilot deployment configuration')
    config = json.loads(config_path.read_text())
    build = json.loads((release / 'build.json').read_text())
    target = build['source_commit']
    manifest = build['manifest']
    runner = release / 'runner'
    if (not re.fullmatch(r'[a-f0-9]{40}', target)
            or not re.fullmatch(r'releases/[A-Za-z0-9.-]+\.json', manifest)
            or revision(runner) != target
            or subprocess.check_output(['git', '-C', str(runner), 'status', '--porcelain', '--untracked-files=no'])):
        raise RuntimeError('Require a clean runner checkout at the receipt’s release commit')
    manifest_body = (runner / manifest).read_bytes()
    if hashlib.sha256(manifest_body).hexdigest() != build.get('manifest_sha256'):
        raise RuntimeError('The release manifest differs from the build receipt')
    baseline = revision(Path(config['installation']))
    if baseline not in json.loads(manifest_body)['supported_from']:
        raise RuntimeError(f'The release manifest does not declare the restored baseline {baseline}')
    state = Path(config['state_directory'])
    if (state / 'active.json').exists() or (state / 'maintenance').exists():
        raise RuntimeError('An unfinished pilot rollout or maintenance session needs recovery')
    selected = select_checkpoint(state, baseline, checkpoint)
    if check_only:
        return {'source_commit': target, 'baseline_source': baseline, 'checkpoint': str(selected)}
    output = Path(tempfile.mkdtemp(prefix='precommit-', dir=release)) / 'precommit_recovery.json'
    print(f'Pilot checkpoint: {selected}\nPilot receipt: {output}', file=sys.stderr, flush=True)
    subprocess.run([
        str(python), '-Bu', 'tools/local/rehearse_platform.py',
        '--config', str(config_path), '--checkpoint', str(selected), '--target', target,
        '--baseline-source', baseline, '--manifest', manifest,
        '--ui-bundle', str(release / 'frontend.tar.gz'),
        '--runtime-bundle', str(release / 'browser-runtime.tar.gz'), '--output', str(output),
    ], cwd=runner, env={**os.environ, 'HEIST_PRIVILEGED_TESTS': '1'}, stdout=sys.stderr, check=True)
    receipt = json.loads(output.read_text())
    if (receipt.get('source_commit') != target or receipt.get('baseline_source') != baseline
            or not receipt.get('transaction') or receipt.get('target_verified') is not True
            or receipt.get('expected_precommit_failure') is not True or receipt.get('baseline_recovered') is not True
            or receipt.get('candidate_committed') is not False):
        raise RuntimeError('The rehearsal did not establish precommit recovery for this release')
    # Older release runners predate the admission receipt names.
    return {**receipt, 'check': 'precommit_recovery', 'passed': True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path)
    parser.add_argument('python', type=Path)
    parser.add_argument('--checkpoint')
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args(argv)
    try:
        print(json.dumps(run_precommit(args.release, args.python, args.checkpoint, check_only=args.check_only)))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
