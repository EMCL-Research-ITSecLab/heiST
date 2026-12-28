"""Regression cases for discovery, prerequisite gates and execution evidence."""
import io
import os
from types import ModuleType
import unittest
from unittest.mock import patch

from tools.testing.suites import PRIVILEGED_SKIP, ProjectLoader, RecordedResult, duplicate_ids


def run_cases(*cases):
    return unittest.TextTestRunner(stream=io.StringIO(), resultclass=RecordedResult).run(
        unittest.TestSuite(cases)
    )


class SuiteRunnerTests(unittest.TestCase):
    def test_imported_cases_are_not_discovered_twice(self):
        class FixtureCase(unittest.TestCase):
            def test_in_another_module(self):
                pass

        module = ModuleType('fixture_consumer')
        module.FixtureCase = FixtureCase
        module.ConsumerCase = type(
            'ConsumerCase', (unittest.TestCase,),
            {'__module__': module.__name__, 'test_local': lambda self: None},
        )

        suite = ProjectLoader().loadTestsFromModule(module)
        self.assertEqual(suite.countTestCases(), 1)
        self.assertEqual(next(iter(next(iter(suite)))).id(), 'fixture_consumer.ConsumerCase.test_local')

    def test_duplicate_ids_include_repeated_cases_only(self):
        case = self.__class__('test_duplicate_ids_include_repeated_cases_only')
        suite = unittest.TestSuite([case, case, self.__class__('test_imported_cases_are_not_discovered_twice')])
        self.assertEqual(duplicate_ids(suite), [case.id()])

    def test_fixture_failure_and_failed_subtest_do_not_produce_success_evidence(self):
        class SetupFailure(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                raise RuntimeError('fixture setup failed')

            def test_never_started(self):
                pass

        class Outcomes(unittest.TestCase):
            def test_passes(self):
                pass

            def test_partial(self):
                with self.subTest(value='bad'):
                    self.fail('fixture regression')

        passed = Outcomes('test_passes')
        result = run_cases(SetupFailure('test_never_started'), passed, Outcomes('test_partial'))
        self.assertEqual(result.testsRun, 2)
        self.assertEqual(result.passed, {passed.id()})
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(len(result.failures), 1)
        self.assertFalse(result.wasSuccessful())

    def test_ci_only_allows_explicit_privileged_opt_out(self):
        class Requirements(unittest.TestCase):
            @unittest.skip(PRIVILEGED_SKIP)
            def test_privileged(self):
                pass

            @unittest.skip('Packet tool is missing')
            def test_missing_tool(self):
                pass

        native = Requirements('test_privileged')
        missing = Requirements('test_missing_tool')
        result = run_cases(native, missing)
        with patch.dict(os.environ, {'HEIST_PRIVILEGED_TESTS': '0'}):
            self.assertEqual([item['test'] for item in result.rejected_skips(allow_privileged=True)],
                             [missing.id()])
        with patch.dict(os.environ, {'HEIST_PRIVILEGED_TESTS': '1'}):
            self.assertEqual(len(result.rejected_skips(allow_privileged=True)), 2)
        self.assertEqual(len(result.rejected_skips()), 2)
