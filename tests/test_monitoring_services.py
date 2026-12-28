"""The production PCAP rotation program runs against isolated local files."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from heist.monitoring import setup_services as services


class PCAPRotationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.captures = self.root / 'pcap'
        self.captures.mkdir()
        self.archives = self.root / 'rotated'
        self.script = self.root / 'rotation.sh'
        self.script.write_text(services.PCAP_ROTATION_SCRIPT_CONTENT.replace(
            '/var/log/suricata/rotated/pcap', str(self.archives)
        ).replace('/var/log/suricata/pcap', str(self.captures)))
        self.commands = self.root / 'bin'
        self.commands.mkdir()

    def add_capture(self, suffix, *, age=600, interface='vpn'):
        path = self.captures / f'suricata_{interface}.pcap.{suffix}'
        path.write_bytes(b'packet fixture\x00' * 20)
        time = path.stat().st_mtime - age
        os.utime(path, (time, time))
        return path

    def fake_command(self, name, script):
        path = self.commands / name
        path.write_text(f'#!/bin/sh\n{script}\n')
        path.chmod(0o700)

    def rotate(self):
        env = {**os.environ, 'PATH': f'{self.commands}:{os.environ["PATH"]}'}
        return subprocess.run(['bash', str(self.script)], env=env, capture_output=True, text=True)

    @unittest.skipUnless(shutil.which('zstd'), 'zstd required to verify round-trip compression')
    def test_rotates_completed_old_captures_as_private_zstd(self):
        old = self.add_capture(9)
        newest = self.add_capture(11)
        recent = self.add_capture(10, age=0)
        kept_open = self.add_capture(8)
        dmz = self.add_capture(1, interface='dmz')
        (self.captures / 'suricata_vpn.pcap.7').symlink_to(dmz)
        original = old.read_bytes()
        self.fake_command('lsof', 'case "$1" in *.8) exit 0;; *) exit 1;; esac')
        result = self.rotate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(old.exists())
        for path in (newest, recent, kept_open, dmz):
            self.assertTrue(path.exists())
        archive, = self.archives.glob('*.zst')
        self.assertEqual(stat.S_IMODE(archive.stat().st_mode), 0o600)
        self.assertEqual(subprocess.check_output(['zstd', '-qdc', str(archive)]), original)
        self.assertIn('Archived: suricata_vpn.pcap.9', result.stdout)
        self.assertEqual(self.rotate().returncode, 0)
        self.assertEqual(list(self.archives.glob('*.zst')), [archive])

    def test_failed_compression_preserves_capture_and_cleans_partial_output(self):
        old = self.add_capture(1)
        self.add_capture(2)
        original = old.read_bytes()
        self.fake_command('zstd', 'printf broken; exit 1')
        result = self.rotate()
        self.assertEqual(result.returncode, 1)
        self.assertIn('ERROR Archiving: suricata_vpn.pcap.1', result.stderr)
        self.assertEqual(old.read_bytes(), original)
        self.assertEqual(list(self.archives.iterdir()), [self.archives / '.rotation.lock'])

    def test_install_registers_cron_and_starts_it_if_needed(self):
        script, log, cron = (self.root / name for name in ('installed.sh', 'log/rotation.log', 'cron'))
        for state in ('active', 'inactive'):
            with (
                self.subTest(state=state),
                patch.multiple(services, PCAP_ROTATION_SCRIPT=str(script), PCAP_ROTATION_LOG=str(log),
                               PCAP_ROTATION_CRON=str(cron), PCAP_ROTATION_INTERVAL='*/20'),
                patch.object(services, 'run_cmd', return_value=Mock(stdout=state)) as run,
                redirect_stdout(StringIO()),
            ):
                services.create_pcap_rotation_script()
                expected = [call(['systemctl', 'is-active', 'cron'], check=False, capture_output=True)]
                if state == 'inactive':
                    expected.extend(call(['systemctl', action, 'cron'], check=True) for action in ('start', 'enable'))
                self.assertEqual(run.call_args_list, expected)
        self.assertEqual(script.read_text(), services.PCAP_ROTATION_SCRIPT_CONTENT)
        self.assertEqual(stat.S_IMODE(script.stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE(log.stat().st_mode), 0o644)
        self.assertIn(f'*/20 * * * * root {script} >> {log}', cron.read_text())

    def test_install_failure_stops_before_touching_cron(self):
        with (
            patch.object(services, 'PCAP_ROTATION_SCRIPT', str(self.root / 'missing/rotation.sh')),
            patch.object(services, 'run_cmd') as run,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
            self.assertRaises(FileNotFoundError),
        ):
            services.create_pcap_rotation_script()
        run.assert_not_called()
