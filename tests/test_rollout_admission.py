"""Production admission needs private passing receipts for this exact release."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from heist.files import sha256
from heist.rollout.config import Deployment
from heist.rollout.admission import CHECKS,configuration_fingerprint,require
from heist.rollout.manifest import Plan
from tools.testing.acceptance import assemble, rehearse_clone, run_strict_tests
from tools.testing.clone_acceptance import select_checkpoint


class AdmissionTests(unittest.TestCase):
    def test_challenge_backup_optout_is_bound_without_invalidating_legacy_default(self):
        from dataclasses import asdict
        import hashlib
        values=asdict(self.config)
        for name in ('acceptance_receipt','acceptance_sha256','backup_challenge_templates','reviewed_browser_baseline'):values.pop(name,None)
        expected=hashlib.sha256(json.dumps(values,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.assertEqual(configuration_fingerprint(self.config),expected)
        self.assertNotEqual(configuration_fingerprint(replace(self.config,backup_challenge_templates=False)),expected)
        with self.assertRaisesRegex(ValueError,'boolean'):replace(self.config,backup_challenge_templates='false')
        split=replace(self.config,reviewed_browser_baseline={'backend':'a'*40,'browser':'b'*40})
        self.assertNotEqual(configuration_fingerprint(split),expected)
        with self.assertRaisesRegex(ValueError,'exact backend/browser'):replace(self.config,reviewed_browser_baseline={'browser':'x'})

    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name);self.root.chmod(0o700)
        self.config=Deployment.load(Path(__file__).resolve().parents[1]/'config/deployment.example.json')
        self.plan=SimpleNamespace(source='a'*40,target='b'*40,rollback=False)
        self.evidence={}
        for name in CHECKS:
            item={'passed':True,'source_commit':'b'*40,'baseline_source':'a'*40,'check':name}
            if name=='strict_tests':
                item={'commit':'b'*40,'dirty':False,'returncode':0,'strict_skips':True,
                      'counts':{'tests':4,'failures':0,'errors':0,'skipped':0,'expected_failures':0}}
            path=self.root/(name+'.json');self.write(path,item)
            self.evidence[name]={'file':path.name,'sha256':sha256(path)}
        self.report={'schema':1,'kind':'production-clone-upgrade','source_commit':'b'*40,
            'baseline_source':'a'*40,'configuration_sha256':configuration_fingerprint(self.config),
            'evidence':self.evidence,'vm_uuids':{k:str(uuid.uuid4()) for k in ('web','database','monitoring')}}

    def write(self,path,value):
        path.write_text(json.dumps(value));path.chmod(0o600)

    def admitted(self):
        path=self.root/'acceptance.json';self.write(path,self.report)
        return replace(self.config,acceptance_receipt=str(path),acceptance_sha256=sha256(path))

    def test_no_receipt_fails_before_maintenance_and_a_complete_bound_receipt_passes(self):
        with self.assertRaisesRegex(RuntimeError,'no maintenance was entered'):
            require(self.config,self.plan)
        accepted=self.admitted()
        self.assertEqual(configuration_fingerprint(accepted),configuration_fingerprint(self.config))
        self.assertEqual(require(accepted,self.plan)['vm_uuids'],self.report['vm_uuids'])

    def test_rollback_requires_the_same_tested_pair_in_reverse_order(self):
        config=self.admitted()
        self.assertEqual(require(config,SimpleNamespace(source='b'*40,target='a'*40,rollback=True)),self.report)
        with self.assertRaisesRegex(RuntimeError,'does not bind'):
            require(config,SimpleNamespace(source='c'*40,target='a'*40,rollback=True))

    def test_source_target_and_deployment_changes_invalidate_admission(self):
        config=self.admitted()
        for plan in (SimpleNamespace(source='c'*40,target='b'*40,rollback=False),
                     SimpleNamespace(source='a'*40,target='c'*40,rollback=False)):
            with self.assertRaisesRegex(RuntimeError,'does not bind'):require(config,plan)
        with self.assertRaisesRegex(RuntimeError,'does not bind'):
            require(replace(config,web_hostname='other.example.edu'),self.plan)

    def test_missing_failed_or_tampered_evidence_is_not_a_release_pass(self):
        path=self.root/'precommit_recovery.json'
        value=json.loads(path.read_text());value['passed']=False;self.write(path,value)
        with self.assertRaisesRegex(RuntimeError,'checksum'):
            require(self.admitted(),self.plan)
        self.evidence['precommit_recovery']['sha256']=sha256(path)
        with self.assertRaisesRegex(RuntimeError,'has not passed'):
            require(self.admitted(),self.plan)
        self.report['evidence']={}
        with self.assertRaisesRegex(RuntimeError,'Complete'):
            require(self.admitted(),self.plan)

    def test_skipped_dirty_or_wrong_source_tests_never_admit(self):
        path=self.root/'strict_tests.json';original=json.loads(path.read_text())
        for changes in ({'dirty':True},{'commit':'c'*40},{'counts':{**original['counts'],'skipped':1}}):
            self.write(path,{**original,**changes});self.evidence['strict_tests']['sha256']=sha256(path)
            with self.assertRaisesRegex(RuntimeError,'strict tests'):
                require(self.admitted(),self.plan)

    def test_symlinks_public_permissions_and_evidence_traversal_are_refused(self):
        config=self.admitted();path=Path(config.acceptance_receipt);path.chmod(0o644)
        with self.assertRaisesRegex(RuntimeError,'private'):require(config,self.plan)
        config=self.admitted();target=self.root/'original.json';path.rename(target);path.symlink_to(target)
        with self.assertRaisesRegex(RuntimeError,'regular'):require(config,self.plan)
        path.unlink();self.evidence['reboot']['file']='../elsewhere.json'
        with self.assertRaisesRegex(RuntimeError,'sibling'):require(self.admitted(),self.plan)

    def test_assembly_requires_passing_receipts_and_writes_an_admissible_report(self):
        config_path = Path(__file__).resolve().parents[1] / 'config/deployment.example.json'
        plan = Plan(3, self.config.installation, self.plan.source, self.plan.target,
                    '0.4.0-rc.7', 'releases/0.4.0-rc.7.json', 'a' * 64,
                    sha256(config_path), (), (), ())
        plan_path = self.root / 'plan.json'
        self.write(plan_path, plan.to_dict())
        vm_uuids = self.report['vm_uuids']
        reboot = self.root / 'reboot.json'
        original = json.loads(reboot.read_text())
        reboot.unlink()
        with self.assertRaisesRegex(ValueError, 'Missing acceptance receipts: reboot'):
            assemble(config_path, plan_path, self.root, vm_uuids)
        self.write(reboot, {**original, 'passed': False})
        with self.assertRaisesRegex(RuntimeError, 'has not passed: reboot'):
            assemble(config_path, plan_path, self.root, vm_uuids)
        self.assertFalse((self.root / 'acceptance.json').exists())
        self.write(reboot, original)
        fields = assemble(config_path, plan_path, self.root, vm_uuids)
        self.assertEqual(require(replace(self.config, **fields), plan), self.report)
        with self.assertRaisesRegex(ValueError, 'already exists'):
            assemble(config_path, plan_path, self.root, vm_uuids)

    def test_strict_runner_uses_the_standard_receipt_and_returns_the_test_exit_code(self):
        with patch('tools.testing.acceptance.postgres.main', return_value=1) as run:
            self.assertEqual(run_strict_tests(self.root), 1)
        run.assert_called_once_with(['--report', str(self.root / 'strict_tests.json')])

    def test_select_checkpoint_requires_complete_matching_infrastructure_backups(self):
        transactions = self.root / 'transactions'
        journal = {'phase': 'COMPLETE', 'checkpoint_ready': True, 'plan': {'source': self.plan.source},
                   'snapshots': {role: {} for role in self.report['vm_uuids']}}
        first = transactions / 'first'
        second = transactions / 'second'
        for path in (first, second):
            path.mkdir(parents=True)
        self.write(first / 'transaction.json', {**journal, 'snapshots': {'web': {}}})
        self.write(second / 'transaction.json', {**journal, 'phase': 'CHECKPOINTING'})
        with self.assertRaisesRegex(RuntimeError, 'No complete baseline checkpoint'):
            select_checkpoint(self.root, self.plan.source)
        self.write(first / 'transaction.json', journal)
        self.assertEqual(select_checkpoint(self.root, self.plan.source), first)
        self.write(second / 'transaction.json', journal)
        with self.assertRaisesRegex(RuntimeError, 'first, second'):
            select_checkpoint(self.root, self.plan.source)
        self.assertEqual(select_checkpoint(self.root, self.plan.source, 'second'), second)
        with self.assertRaisesRegex(ValueError, 'transaction ID'):
            select_checkpoint(self.root, self.plan.source, '../first')

    def test_workstation_clone_verifies_isolation_before_ssh_and_saves_receipt(self):
        directory = self.root / 'clone'
        receipt = {'check': 'precommit_recovery', 'passed': True}
        with patch('tools.local.verify_pilot_offline.verify') as verify, \
             patch('tools.local.nested_pilot.ssh_args', return_value=['ssh', 'root@127.0.0.1']), \
             patch('tools.testing.acceptance.subprocess.run') as ssh:
            def execute(*args, **kwargs):
                verify.assert_called_once_with(self.root)
                return SimpleNamespace(stdout=json.dumps(receipt), returncode=0)
            ssh.side_effect = execute
            result = rehearse_clone(self.root, Path('/root/release'), Path('/usr/bin/python3'), directory)
            command = ssh.call_args.args[0]
            self.assertIn('StrictHostKeyChecking=yes', command)
            self.assertEqual(command[-1], '/usr/bin/python3 - /root/release /usr/bin/python3')
            with self.assertRaisesRegex(ValueError, 'receipt already exists'):
                rehearse_clone(self.root, Path('/root/release'), Path('/usr/bin/python3'), directory)
            ssh.assert_called_once()
        self.assertEqual(json.loads(Path(result['receipt']).read_text()), receipt)
        self.assertEqual(set(result['missing_receipts']), CHECKS - {'precommit_recovery'})
