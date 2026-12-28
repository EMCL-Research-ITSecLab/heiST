#!/usr/bin/env python3
"""Run the maintained Python and browser suites without provisioning infrastructure."""
import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools/local')]

from tools.testing.suites import RecordedResult, SUITE_NAMES, duplicate_ids, load_suite


def _write(path, value):
    from heist.files import write_json
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    write_json(path, value)


def _counts(result, discovered):
    return {
        'discovered': discovered,
        'tests': result.testsRun,
        'passed': len(result.passed),
        'failures': len(result.failures),
        'errors': len(result.errors),
        'skipped': len(result.skipped),
        'expected_failures': len(result.expectedFailures),
        'unexpected_successes': len(result.unexpectedSuccesses),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=SUITE_NAMES, default='python')
    parser.add_argument('--function-trace', type=Path, help='Record function entries and reviewed test evidence')
    parser.add_argument('--report', type=Path, help='Write a private JSON report with source provenance')
    gates = parser.add_mutually_exclusive_group()
    gates.add_argument('--fail-on-skip', action='store_true', help='Require every test, including privileged tests')
    gates.add_argument('--ci', action='store_true', help='Require all tests except explicitly opted-out privileged tests')
    args = parser.parse_args(argv)
    for output in (args.function_trace, args.report):
        if output and (output.exists() or output.is_symlink()):
            parser.error('Use a new report or function trace path')
    if args.report and args.function_trace and args.report.resolve() == args.function_trace.resolve():
        parser.error('Report and function trace paths must be different')
    if args.function_trace and args.suite != 'python':
        parser.error('Function traces are only supported by the Python suite')

    started = time.monotonic()
    suite = load_suite(args.suite)
    discovered = suite.countTestCases()
    duplicates = duplicate_ids(suite)
    if duplicates:
        parser.error('Duplicate tests: ' + ', '.join(duplicates))
    if not discovered:
        parser.error('No tests discovered')

    if args.function_trace:
        from tools.function_inventory import FunctionTrace
        tracing = FunctionTrace()
    else:
        tracing = nullcontext()
    with tracing as trace:
        result = unittest.TextTestRunner(verbosity=2, resultclass=RecordedResult).run(suite)

    if args.function_trace:
        from tools.function_inventory import evaluate
        mapping = ROOT / 'verification/functions.json'
        verification = json.loads(mapping.read_text()) if mapping.exists() else {}
        _write(args.function_trace, {'schema': 1, 'calls': trace.calls,
                                    'functions': evaluate(trace.calls, verification, passed_tests=result.passed)})

    counts = _counts(result, discovered)
    rejected_skips = result.rejected_skips(allow_privileged=args.ci)
    strict = args.fail_on_skip or args.ci
    failed_gate = strict and (rejected_skips or result.expectedFailures)
    if failed_gate:
        print('Test prerequisites or expected failures did not meet the selected gate.', file=sys.stderr)
    returncode = int(not result.wasSuccessful() or bool(failed_gate) or not counts['passed'])
    if args.report:
        commit = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
        dirty = bool(subprocess.check_output(['git', '-C', str(ROOT), 'status', '--porcelain']))
        _write(args.report, {'schema': 1, 'suite': args.suite, 'commit': commit, 'dirty': dirty,
                            'completed_at': datetime.now(timezone.utc).isoformat(),
                            'duration_seconds': round(time.monotonic() - started, 3),
                            'counts': counts,
                            'failures': [test.id() for test, _ in result.failures + result.errors]
                            + [test.id() for test in result.unexpectedSuccesses],
                            'skipped': [{'test': test.id(), 'reason': reason} for test, reason in result.skipped],
                            'rejected_skips': rejected_skips if strict else [],
                            'returncode': returncode, 'strict_skips': args.fail_on_skip, 'ci': args.ci})
    return returncode


if __name__ == '__main__':
    raise SystemExit(main())
