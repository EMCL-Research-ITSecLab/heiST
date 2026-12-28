"""Verify rollout preflight using real Git objects and fake host/guest boundaries."""
from dataclasses import replace
import hashlib
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from heist.rollout import pve
from heist.rollout.manifest import Plan, revision


DATABASE_UUID = '5898f7b2-d8bd-42e0-a43e-d90f0f7d19b6'
WEB_UUID = '923e4567-e89b-12d3-a456-426614174000'
MONITORING_UUID = '923e4567-e89b-12d3-a456-426614174001'


class RolloutPreflightTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repo = self.root / 'installation'
        self.repo.mkdir()
        (self.repo / "bin").mkdir()
        self.backup = self.root / 'backup'
        self.backup.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.email', 'tests@example.invalid')
        self.git('config', 'user.name', 'Rollout tests')
        self.git('config', 'commit.gpgsign', 'false')

        self.file('heist/worker.py', 'old')
        self.file('heist.egg-info/SOURCES.txt', 'generated')
        self.file('webserver/html/index.php', 'fixture-legacy-page')
        self.git('add', '.')
        self.git('commit', '-qm', 'source')
        source = revision(self.repo, 'HEAD')
        self.file('new-target.py', 'fixture-target')
        self.git('add', '.')
        self.git('commit', '-qm', 'target')
        target = revision(self.repo, 'HEAD')
        self.git('checkout', '-q', '--detach', source)
        self.plan = Plan(3, str(self.repo), source, target, '1.0', 'release.json', 'manifest', 'reviewed', (), (), ())
        self.pve = pve.PVE.__new__(pve.PVE)
        self.pve.installation, self.pve.node = self.repo, 'fixture-node'
        self.pve.config_sha256 = 'reviewed'
        self.pve.marker = self.root / 'maintenance'
        self.pve.environment = {}
        self.vms = {}
        self.vm_configs = {}
        for role, vmid, user, unique_id in (
            ('database', 100, 'root', DATABASE_UUID), ('web', 101, 'operator', WEB_UUID),
            ('monitoring', 102, 'root', MONITORING_UUID),
        ):
            ssh = Mock()
            ssh.run.return_value.stdout = (unique_id.upper() + '\n').encode()
            self.vms[role] = SimpleNamespace(role=role, vmid=vmid, name=role, ssh=ssh, user=user, host=role + '.invalid')
            self.vm_configs[role] = {'name': role, 'smbios1': 'uuid=' + unique_id, 'scsi0': 'local:disk,size=1G'}
        self.pve.config = SimpleNamespace(vms=list(self.vms.values()), vm=self.vms.__getitem__,
                                          backup_directory=str(self.backup), web_root='/srv/web')
        self.pve.database = SimpleNamespace(host=self.vms['database'].host)
        self.cleanup_state = b'exited'
        self.pve.command = Mock(side_effect=lambda argv: b'pve-manager/9.1.0' if argv == ['pveversion'] else self.cleanup_state)
        self.pve.configuration = Mock(side_effect=lambda vm: self.vm_configs[vm.role])
        self.pve.configuration_with_capacity = self.pve.configuration
        self.pve.is_running = Mock(return_value=True)
        self.pve.browser_runtime_active = Mock(return_value=True)
        self.pve.assert_idle = Mock()
        self.pve._health = Mock()
        self.pve._check_vm_backup_capacity = Mock()
        self.pve.remote, self.pve.request = Mock(), Mock()
        self.build_plan = self.enterContext(patch.object(pve, 'build_plan', return_value=self.plan))
        self.browser = self.enterContext(patch('heist.rollout.browser_deployment.verify_guest'))
        self.migrations = self.enterContext(patch('heist.rollout.migrations.verify_applied'))
        self.enterContext(patch.object(pve, 'os', SimpleNamespace(geteuid=lambda: 0)))
        real_is_dir = Path.is_dir
        self.enterContext(patch.object(Path, 'is_dir', lambda path: path == Path('/etc/pve/local') or real_is_dir(path)))

    def file(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args], stderr=subprocess.STDOUT)

    def test_application_checks_runtime_ssh_endpoints_and_waits_for_baseline(self):
        self.pve.preflight(self.plan, application=True)
        self.build_plan.assert_called_once_with(self.repo, self.plan.target, 'release.json', 'reviewed', None, None)
        self.assertEqual(self.pve.configuration.call_count, 3)
        self.vms['database'].ssh.run.assert_called_once_with(['cat', '/sys/class/dmi/id/product_uuid'])
        self.vms['web'].ssh.run.assert_has_calls([
            call(['sudo', '-n', 'cat', '/sys/class/dmi/id/product_uuid']),
            call(['sh', '-c', 'command -v iptables ip6tables iptables-restore ip6tables-restore apache2ctl python3 >/dev/null']),
        ])
        self.browser.assert_called_once_with(self.pve, self.plan.source)
        self.migrations.assert_called_once_with(self.pve.database, self.plan)
        self.pve.assert_idle.assert_called_once_with(allow_ready=True, keep_instances=True)
        self.pve._health.assert_called_once_with(legacy=True, local_web=False)
        self.pve._check_vm_backup_capacity.assert_not_called()

    def test_refuses_unreviewed_plans_runtime_mismatch_or_startup_cleanup(self):
        for plan, runtime, cleanup, message in (
            (replace(self.plan, schema=2), True, b'exited', 'protocol 3'),
            (replace(self.plan, rollback=True), True, b'exited', 'protocol 3'),
            (self.plan, False, b'exited', 'Flask browser runtime'),
            (self.plan, True, b'running', 'startup cleanup'),
        ):
            with self.subTest(message=message):
                self.pve.browser_runtime_active.return_value = runtime
                self.cleanup_state = cleanup
                with self.assertRaisesRegex(RuntimeError, message):
                    self.pve.preflight(plan, application=True)
        self.pve.configuration.assert_not_called()
        self.pve._health.assert_not_called()

    def test_refuses_source_config_plan_or_database_changes_before_ssh(self):
        for plan, current_plan, db_host, message in (
            (replace(self.plan, config_sha256='changed'), self.plan, self.pve.database.host, 'configuration differs'),
            (replace(self.plan, installation=str(self.root)), self.plan, self.pve.database.host, 'source changed'),
            (replace(self.plan, source=self.plan.target), self.plan, self.pve.database.host, 'source changed'),
            (self.plan, replace(self.plan, version='different'), self.pve.database.host, 'Release/configuration changed'),
            (self.plan, self.plan, 'wrong.invalid', 'not the checkpointed database VM'),
        ):
            with self.subTest(message=message):
                self.build_plan.return_value = current_plan
                self.pve.database.host = db_host
                with self.assertRaisesRegex(RuntimeError, message):
                    self.pve.preflight(plan, application=True)
        self.pve.configuration.assert_not_called()

    def test_preflight_refuses_non_root_unsupported_python_and_old_pve(self):
        with patch.object(pve.os, 'geteuid', return_value=1000), self.assertRaisesRegex(RuntimeError, 'require root'):
            self.pve.preflight(self.plan, application=True)
        with patch.object(pve.sys, 'version_info', (3, 11)), self.assertRaisesRegex(RuntimeError, 'requires Python'):
            self.pve.preflight(self.plan, application=True)
        self.pve.command.side_effect = [b'dead', b'pve-manager/8.4']
        with self.assertRaisesRegex(RuntimeError, 'Proxmox VE 9'):
            self.pve.preflight(self.plan, application=True)

    def test_refuses_dirty_source_and_target_collisions_but_captures_reviewed_bytes(self):
        modified = self.file('heist/worker.py', 'local edit')
        self.file('heist.egg-info/SOURCES.txt', 'local package metadata')
        with self.assertRaisesRegex(RuntimeError, 'locally modified: heist/worker.py'):
            self.pve.preflight(self.plan, application=True)
        self.pve.config.reviewed_source_files = {'heist/worker.py': hashlib.sha256(modified.read_bytes()).hexdigest()}
        self.pve.config.reviewed_source_commit = self.plan.source
        self.file('new-target.py', 'private local contents')
        with self.assertRaisesRegex(RuntimeError, 'collides with an untracked local file'):
            self.pve.preflight(self.plan, application=True)
        (self.repo / 'new-target.py').unlink()
        self.pve.preflight(self.plan, application=True)
        self.assertEqual(self.pve.generated['heist/worker.py'], modified.read_bytes().hex())
        self.assertEqual(self.pve.generated_modes['heist/worker.py'], modified.stat().st_mode & 0o777)
        self.assertEqual(self.pve.generated['heist.egg-info/SOURCES.txt'], b'local package metadata'.hex())

    def test_mismatch_unavailable_vm_or_unverified_ssh_endpoint_blocks_rollout(self):
        original = dict(self.vm_configs['database'])
        for config, running, uuid, message in (
            ({**original, 'name': 'other'}, True, DATABASE_UUID, 'VM identity differs'),
            ({**original, 'template': '1'}, True, DATABASE_UUID, 'VM identity differs'),
            (original, False, DATABASE_UUID, 'must be running'),
            ({'name': original['name']}, True, DATABASE_UUID, 'does not match'),
            (original, True, WEB_UUID, 'does not match'),
        ):
            with self.subTest(message=message):
                self.vm_configs['database'] = config
                self.pve.is_running.return_value = running
                self.vms['database'].ssh.run.return_value.stdout = uuid.encode()
                with self.assertRaisesRegex(RuntimeError, message):
                    self.pve.preflight(self.plan, application=True)
        self.vms['web'].ssh.run.assert_not_called()
        self.pve._health.assert_not_called()

    def test_backup_path_and_existing_maintenance_fail_before_guest_verification(self):
        self.pve.config.backup_directory = str(self.root / 'missing')
        with self.assertRaisesRegex(RuntimeError, 'existing directory'):
            self.pve.preflight(self.plan, application=True)
        mirror = self.root / 'linked'
        mirror.symlink_to(self.backup)
        self.pve.config.backup_directory = str(mirror)
        with self.assertRaisesRegex(RuntimeError, 'existing directory'):
            self.pve.preflight(self.plan, application=True)
        self.pve.config.backup_directory = str(self.backup)
        self.pve.marker.touch()
        with self.assertRaisesRegex(RuntimeError, 'must be resumed'):
            self.pve.preflight(self.plan, application=True)
        self.browser.assert_not_called()
        self.pve.assert_idle.assert_not_called()

    def test_legacy_recovery_sums_exclusive_disks_and_verifies_legacy_source(self):
        plan = replace(self.plan, rollback=True, web_before=('index.php', 'composer.lock'),
                       web_after=('index.php', 'composer.lock'))
        self.pve.browser_runtime_active.return_value = False
        for role, vm in self.vm_configs.items():
            vm.update(ide2='none,media=cdrom', sata4='local:cloudinit', name=role)
        self.pve.config.reviewed_source_commit = self.plan.source
        self.pve.config.reviewed_web_files = {'index.php': 'a' * 64}
        self.pve.preflight(plan)
        self.pve._check_vm_backup_capacity.assert_called_once_with(self.backup, 3 * 1024**3)
        self.pve.remote.assert_called_once_with(self.vms['web'], pve.web.VALIDATE, {
            'root': '/srv/web', 'before': {'index.php': 'a' * 64}, 'after': {'index.php': None},
        })
        self.pve.request.assert_called_once_with('GET', '/nodes/fixture-node/qemu', None)
        self.pve.assert_idle.assert_called_once_with(allow_ready=True)
        self.migrations.assert_not_called()

    def test_legacy_recovery_refuses_uncheckpointed_disks_and_external_state(self):
        plan = replace(self.plan, rollback=True)
        original = dict(self.vm_configs['database'])
        for config, message in (
            ({**original, 'usb0': 'fixture'}, 'external state'),
            ({**original, 'scsi0': 'store:disk,backup=0,size=1G'}, 'backed up exclusively'),
            ({**original, 'scsi0': 'store:disk,shared=1,size=1G'}, 'backed up exclusively'),
            ({**original, 'scsi0': 'store:disk'}, 'determine checkpoint disk capacity'),
        ):
            with self.subTest(config=config):
                self.vm_configs['database'] = config
                with self.assertRaisesRegex(RuntimeError, message):
                    self.pve.preflight(plan)
        self.pve._check_vm_backup_capacity.assert_not_called()
