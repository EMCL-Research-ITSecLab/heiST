"""Run release acceptance checks and assemble production-clone evidence."""

import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from heist.files import maintenance_lock, private_directory, sha256, write_json
from heist.rollout.admission import CHECKS, configuration_fingerprint, evidence_sha256, validate_report
from heist.rollout.config import Deployment
from heist.rollout.manifest import Plan
from tools.testing import postgres


def run_strict_tests(directory):
    directory = (private_directory(directory.absolute()) if directory is not None
                 else Path(tempfile.mkdtemp(prefix='heist-acceptance-')))
    report = directory / 'strict_tests.json'
    print(f'Strict test receipt will be written to {report}', flush=True)
    print(f'Test output will be written to {report.with_suffix(".log")}', flush=True)
    return postgres.main(['--report', str(report)])


def rehearse_clone(work, release, python, directory, checkpoint=None, *, check_only=False):
    from tools.local.nested_pilot import ssh_args
    from tools.local.verify_pilot_offline import verify

    work = work.resolve(strict=True)
    arguments = ['/usr/bin/python3', '-', str(release), str(python)]
    if checkpoint:
        arguments.extend(['--checkpoint', checkpoint])
    if check_only:
        arguments.append('--check-only')

    def run():
        verify(work)
        sys.stdout.flush()
        ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', *ssh_args(work)[1:]]
        driver = Path(__file__).with_name('clone_acceptance.py').read_text()
        result = subprocess.run(ssh + [shlex.join(arguments)], input=driver, text=True,
                                stdout=subprocess.PIPE)
        if result.returncode:
            raise RuntimeError(f'Pilot acceptance exited with status {result.returncode}')
        return json.loads(result.stdout)

    if check_only:
        return run()

    directory = (directory if directory is not None else work / 'acceptance-evidence').absolute()
    with maintenance_lock(directory):
        path = directory / 'precommit_recovery.json'
        if path.exists() or path.is_symlink():
            raise ValueError(f'Precommit recovery receipt already exists at {path}; use a new evidence directory to rerun')
        write_json(path, run())
    return {'receipt': str(path), 'missing_receipts': sorted(name for name in CHECKS
                                                            if not (directory / f'{name}.json').is_file())}


def assemble(config_path, plan_path, directory, vm_uuids):
    config = Deployment.load(config_path)
    plan = Plan.from_dict(json.loads(plan_path.read_text()))
    if plan.schema != 3 or plan.rollback:
        raise ValueError('Use a protocol 3 upgrade plan')
    if plan.config_sha256 != sha256(config_path):
        raise ValueError('Use the deployment configuration that generated the plan')

    directory = directory.absolute()
    output = directory / 'acceptance.json'
    with maintenance_lock(directory):
        if output.exists() or output.is_symlink():
            raise ValueError(f'Acceptance report already exists at {output}')
        missing = [name for name in sorted(CHECKS) if not (directory / f'{name}.json').exists()]
        if missing:
            raise ValueError('Missing acceptance receipts: ' + ', '.join(missing))
        evidence = {}
        for name in sorted(CHECKS):
            path = directory / f'{name}.json'
            evidence[name] = {'file': path.name, 'sha256': evidence_sha256(path)}
        report = {
            'schema': 1,
            'kind': 'production-clone-upgrade',
            'source_commit': plan.target,
            'baseline_source': plan.source,
            'configuration_sha256': configuration_fingerprint(config),
            'evidence': evidence,
            'vm_uuids': vm_uuids,
        }
        validate_report(config, plan, report, directory)
        write_json(output, report)
        return {'acceptance_receipt': str(output), 'acceptance_sha256': evidence_sha256(output)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    strict = commands.add_parser('strict', help='Run the workstation suite against disposable PostgreSQL')
    strict.add_argument('--evidence-dir', type=Path, help='Private output directory (default: a new temporary directory)')
    clone = commands.add_parser('clone', help='Run precommit recovery on an isolated pilot from the workstation')
    clone.add_argument('--work', required=True, type=Path, help='Local isolated pilot workspace')
    clone.add_argument('--release-dir', required=True, type=Path, help='Staged release directory inside the pilot')
    clone.add_argument('--python', type=Path, default=Path('/root/heiST/.venv/bin/python'), help='Python inside the pilot')
    clone.add_argument('--evidence-dir', type=Path, help='Local receipt directory (default: WORK/acceptance-evidence)')
    clone.add_argument('--checkpoint', help='Select a baseline checkpoint transaction if there are multiple')
    clone.add_argument('--check-only', action='store_true', help='Check isolation and checkpoint selection without starting rehearsal')
    assembly = commands.add_parser('assemble', help='Validate and bundle completed production-clone receipts')
    assembly.add_argument('--config', required=True, type=Path, help='Reviewed production deployment JSON')
    assembly.add_argument('--plan', required=True, type=Path, help='Upgrade plan made with this deployment JSON')
    assembly.add_argument('--evidence-dir', required=True, type=Path, help='Private directory of CHECK.json receipts')
    for role in ('web', 'database', 'monitoring'):
        assembly.add_argument(f'--{role}-uuid', required=True, help=f'Restored clone {role} VM UUID')
    args = parser.parse_args(argv)
    try:
        if args.command == 'strict':
            return run_strict_tests(args.evidence_dir)
        if args.command == 'clone':
            result = rehearse_clone(args.work, args.release_dir, args.python, args.evidence_dir,
                                    args.checkpoint, check_only=args.check_only)
        else:
            vm_uuids = {role: getattr(args, f'{role}_uuid') for role in ('web', 'database', 'monitoring')}
            result = assemble(args.config, args.plan, args.evidence_dir, vm_uuids)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
