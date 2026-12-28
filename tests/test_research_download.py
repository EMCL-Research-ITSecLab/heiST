"""Storage relay failures are closed, bounded and visible to the caller."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from heist.api.public.errors import ApiError
from heist.api.public.research_download import check_export, download, storage_command


class ResearchDownloadTests(unittest.TestCase):
    def worker(self, replies, code=0):
        script = 'import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(%r); sys.exit(%d)'
        process = subprocess.Popen(
            [sys.executable, '-c', script % (replies, code)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        self.addCleanup(self.close_worker, process)
        return process

    @staticmethod
    def close_worker(process):
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        process.stdout.close()
        process.stdin.close()

    def test_refuses_missing_config_and_reports_launch_failure_without_host_details(self):
        with self.assertRaises(ApiError) as missing:
            storage_command('relative/ssh.conf', 'heist-research-export')
        self.assertEqual(missing.exception.status, 503)
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'ssh.conf'
            config.touch()
            with patch('heist.api.public.research_download.subprocess.Popen', side_effect=OSError('private host')) as launch:
                with self.assertRaises(ApiError) as failed:
                    storage_command(config, 'heist-research-export')
                self.assertEqual(str(failed.exception), 'Research storage unavailable')
                self.assertIn('StrictHostKeyChecking=yes', launch.call_args.args[0])
                self.assertIn('ClearAllForwardings=yes', launch.call_args.args[0])

    def test_partial_or_failed_probe_cannot_start_a_download(self):
        for output, code in ((b'', 0), (b'OK', 0), (b'OK\n', 1)):
            with self.subTest(output=output, code=code):
                process = self.worker(output, code)
                with patch('heist.api.public.research_download.storage_command', return_value=process):
                    with self.assertRaises(ApiError) as failed:
                        check_export('fixture.conf', 7, 91)
                self.assertEqual(failed.exception.status, 503)
                self.assertIsNotNone(process.poll())
                self.assertTrue(process.stdout.closed)

    def test_timeout_cleans_up_worker(self):
        process = self.worker(b'')
        with patch('heist.api.public.research_download.storage_command', return_value=process):
            with patch('heist.api.public.research_download.select.select', return_value=([], [], [])):
                with self.assertRaises(ApiError) as failed:
                    download('fixture.conf', 7, 91)
        self.assertEqual(failed.exception.status, 503)
        self.assertIsNotNone(process.poll())
        self.assertTrue(process.stdout.closed)

    def test_interrupted_stream_surfaces_error_and_reaps_worker(self):
        process = self.worker(b'OK\npartial archive', 1)
        with patch('heist.api.public.research_download.storage_command', return_value=process):
            response = download('fixture.conf', 7, 91)
        try:
            self.assertEqual(next(response.response), b'partial archive')
            with self.assertRaisesRegex(OSError, 'transfer interrupted'):
                next(response.response)
        finally:
            response.close()
        self.assertEqual(process.returncode, 1)
        self.assertTrue(process.stdout.closed)
