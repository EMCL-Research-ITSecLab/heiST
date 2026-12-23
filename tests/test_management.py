"""Operator read models must preserve uncertainty and hide private recovery data."""
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from heist.platform.management import host_capacity, maintenance, transaction_history


class ManagementTests(unittest.TestCase):
    def test_unreadable_or_truncated_transaction_history_does_not_imply_empty_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            alias=root/'alias';alias.symlink_to(root,target_is_directory=True)
            self.assertTrue(transaction_history(alias)['unavailable'])
            directory=root/'transactions';directory.mkdir()
            broken=directory/'broken';broken.mkdir();(broken/'transaction.json').write_text('{')
            self.assertTrue(transaction_history(directory)['truncated'])
            for i in range(501):(directory/('irrelevant.'+str(i))).touch()
            self.assertTrue(transaction_history(directory)['truncated'])

    def test_capacity_rejects_missing_malformed_and_impossible_measurements(self):
        value={'memory':{'total':100,'used':50},'rootfs':{'total':500,'used':10},'cpuinfo':{'cpus':8},'cpu':.5}
        def run(*args,**kwargs):
            self.assertEqual(kwargs['timeout'],3)
            self.assertNotIn('shell',kwargs)
            return SimpleNamespace(stdout=json.dumps(value))
        self.assertEqual(host_capacity(run=run)['cpu_percent'],50)
        for changed in ({'memory':{'total':100,'used':101}},{'cpu':float('nan')},{'cpuinfo':{'cpus':True}},{'rootfs':{}}):
            with self.subTest(changed=changed):
                with patch.dict(value,changed):self.assertEqual(host_capacity(run=run),{'status':'unavailable'})
        self.assertEqual(host_capacity(run=lambda *a,**k:SimpleNamespace(stdout='x'*65537)),{'status':'unavailable'})

    def test_maintenance_exposes_only_validated_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            transaction = root/'transactions/test-1'
            transaction.mkdir(parents=True)
            (transaction/'transaction.json').write_text(json.dumps({
                'plan': {'version': '0.4.0-rc.5', 'password': 'never expose'},
                'phase': 'RECOVERY_REQUIRED', 'checkpoint_ready': True, 'committed': False,
                'private': 'secret',
            }))
            settings = {'HEIST_STATE_DIRECTORY': temporary, 'HEIST_MAINTENANCE_FILE': str(root/'maintenance')}
            with patch('heist.platform.operations.release_status', return_value={'commit': 'a'*40}):
                result = maintenance(settings)
            self.assertEqual(result['release'], {'commit': 'a'*40})
            self.assertFalse(result['maintenance'])
            self.assertEqual(result['transactions'], [{
                'id': 'test-1', 'version': '0.4.0-rc.5', 'phase': 'RECOVERY_REQUIRED',
                'checkpoint_recorded': True, 'committed': False,
            }])
            self.assertNotIn('secret', json.dumps(result))
            self.assertNotIn('password', json.dumps(result))
