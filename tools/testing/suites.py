"""Shared discovery and result accounting for the maintained unittest suites."""
from collections import Counter
import os
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
BROWSER_MODULES = (
    'tests.browser.ui_smoke',
    'tests.browser.ui_management',
    'tests.browser.ui_layout',
)
SUITE_NAMES = ('python', 'browser', 'browser-database')
PRIVILEGED_SKIP = 'Requires explicit HEIST_PRIVILEGED_TESTS=1'


class ProjectLoader(unittest.TestLoader):
    def loadTestsFromModule(self, module, *, pattern=None):
        # Importing a fixture from another test module must not run its tests a second time.
        cases = [
            self.loadTestsFromTestCase(value)
            for name in dir(module)
            if isinstance(value := getattr(module, name), type)
            and issubclass(value, unittest.TestCase)
            and value.__module__ == module.__name__
        ]
        suite = self.suiteClass(cases)
        load_tests = getattr(module, 'load_tests', None)
        return load_tests(self, suite, pattern) if load_tests else suite


def iter_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from iter_cases(item)
        else:
            yield item


def load_suite(name):
    loader = ProjectLoader()
    if name == 'python':
        return loader.discover(str(ROOT / 'tests'), pattern='test_*.py', top_level_dir=str(ROOT))
    if name == 'browser':
        return loader.loadTestsFromNames(BROWSER_MODULES)
    if name == 'browser-database':
        return loader.loadTestsFromName('tests.browser.ui_database')
    raise ValueError(f'Unknown test suite {name!r}')


class RecordedResult(unittest.TextTestResult):
    def __init__(self, stream, descriptions, verbosity):
        super().__init__(stream, descriptions, verbosity)
        self.passed = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.add(test.id())

    def rejected_skips(self, *, allow_privileged=False):
        allow_opt_out = allow_privileged and os.environ.get('HEIST_PRIVILEGED_TESTS') != '1'
        return [
            {'test': test.id(), 'reason': reason}
            for test, reason in self.skipped
            if not (allow_opt_out and reason == PRIVILEGED_SKIP)
        ]


def duplicate_ids(suite):
    return sorted(name for name, count in Counter(test.id() for test in iter_cases(suite)).items() if count > 1)
