"""New deployments use the application rollout and existing journals can be recovered."""
import io
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from heist.files import sha256
from heist.rollout.cli import main
from heist.rollout.controller import Transaction
from heist.rollout.manifest import Plan


class RolloutCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root/'deployment.json'
        example = Path(__file__).resolve().parents[1]/'config/deployment.example.json'
        self.config.write_bytes(example.read_bytes())
        self.plan = Plan(1, '/fixture', 'old', 'a'*40, '0.2.0', 'manifest', 'sha', sha256(self.config), (), (), ())

    def test_old_plan_is_rejected_before_constructing_host_operations(self):
        source = self.root / 'plan.json'
        source.write_text(json.dumps(self.plan.to_dict()))
        with patch('sys.stderr', new_callable=io.StringIO), patch('heist.rollout.pve.PVE') as operations:
            with self.assertRaises(SystemExit) as error:
                main(['apply', '--config', str(self.config), '--plan', str(source)])
            self.assertEqual(error.exception.code, 2)
            operations.assert_not_called()

    def test_existing_configuration_can_keep_retired_receipt_settings(self):
        from heist.rollout.config import Deployment

        original = Deployment.load(self.config)
        config = json.loads(self.config.read_text())
        config.update(acceptance_receipt='/old/report.json', acceptance_sha256='a'*64)
        self.config.write_text(json.dumps(config))
        self.assertEqual(Deployment.load(self.config), original)

    def test_browser_apply_uses_the_application_rollout(self):
        plan = replace(self.plan, schema=3)
        source = self.root / 'plan.json'
        source.write_text(json.dumps(plan.to_dict()))
        controller = Mock()
        controller.apply_application.return_value = Transaction(self.root / 'transaction', {'phase': 'COMPLETE', 'plan': plan.to_dict()})
        with patch('heist.rollout.pve.PVE'), patch('heist.rollout.cli.Controller', return_value=controller), patch('sys.stdout', new_callable=io.StringIO):
            self.assertEqual(main(['apply', '--config', str(self.config), '--plan', str(source)]), 0)
        controller.apply_application.assert_called_once_with(plan)
        controller.apply.assert_not_called()

    def test_recovery_rehearsal_refuses_before_loading_config_without_explicit_fixture_optin(self):
        from tools.local.rehearse_recovery import main as rehearse
        with patch.dict('os.environ', {'HEIST_PRIVILEGED_TESTS': '0'}), \
             patch('tools.local.rehearse_recovery.Deployment.load') as load:
            with self.assertRaisesRegex(RuntimeError, 'disposable heist-pilot'):
                rehearse(['--config', '/nonexistent/config', '--transaction', 'fixture', '--confirm-version', '0.2.0'])
            load.assert_not_called()


class ExternalBaselineAuditTests(unittest.TestCase):
    def test_external_dump_and_unsupported_source_flag_never_bypass_isolation(self):
        from tools.local.rehearse_migrations import main as rehearse
        with patch.dict('os.environ',{'HEIST_PRIVILEGED_TESTS':'0'}),patch('tools.local.rehearse_migrations.Deployment.load') as load:
            with self.assertRaisesRegex(RuntimeError,'disposable heist-pilot'):
                rehearse(['--config','/missing','--output','/missing','--baseline-dump','/private/database.backup',
                    '--baseline-source','e'*40,'--baseline-sha256','a'*64,'--audit-unsupported-source'])
            load.assert_not_called()

    def test_external_dump_requires_private_ownership_exact_digest_and_archive_header(self):
        from tools.local.rehearse_migrations import external_baseline_source
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'database.backup';path.write_bytes(b'PGDMP-reviewed-fixture');path.chmod(0o600)
            digest=sha256(path)
            with patch.object(Path,'stat',return_value=SimpleNamespace(st_uid=0,st_mode=0o100600)):
                self.assertEqual(external_baseline_source(path,digest,'e'*40),'e'*40)
                with self.assertRaisesRegex(RuntimeError,'reviewed checksum'):
                    external_baseline_source(path,'b'*64,'e'*40)
            for owner,mode in ((1000,0o100600),(0,0o100644)):
                with patch.object(Path,'stat',return_value=SimpleNamespace(st_uid=owner,st_mode=mode)):
                    with self.assertRaisesRegex(RuntimeError,'private root-owned'):
                        external_baseline_source(path,digest,'e'*40)
            path.write_bytes(b'invalid dump')
            with patch.object(Path,'stat',return_value=SimpleNamespace(st_uid=0,st_mode=0o100600)):
                with self.assertRaisesRegex(RuntimeError,'custom archive'):
                    external_baseline_source(path,sha256(path),'e'*40)
