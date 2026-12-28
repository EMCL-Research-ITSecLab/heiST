"""Check replay publication, provenance and isolation arguments with inert engines."""
from contextlib import redirect_stderr
from hashlib import sha256
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

from heist.monitoring import research_analyze

IMAGE = 'sha256:' + 'a' * 64


class ResearchAnalysisTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.chunk = self.root / 'chunk'
        self.chunk.mkdir()
        self.capture = self.chunk / 'payload.pcapng'
        self.capture.write_bytes(b'fixture capture')
        self.metadata = self.chunk / 'manifest.json'
        self.manifest = {'attempt_id': 91, 'kind': 'packets', 'bytes': self.capture.stat().st_size,
                         'sha256': sha256(self.capture.read_bytes()).hexdigest()}
        self.metadata.write_text(json.dumps(self.manifest))
        self.output = self.root / 'analysis.tar.zst'
        self.engine_status = 0

        self.engine = MagicMock()
        self.engine.__enter__.return_value = self.engine
        self.engine.wait.side_effect = lambda **_: self.engine_status
        self.engine.poll.side_effect = lambda: self.engine_status

        self.transport = Mock(wraps=subprocess)
        self.transport.PIPE = subprocess.PIPE
        self.transport.DEVNULL = subprocess.DEVNULL
        self.transport.SubprocessError = subprocess.SubprocessError
        self.transport.Popen.side_effect = self.replay_fixture
        self.transport.run.side_effect = self.local_commands
        self.enterContext(patch.object(research_analyze, 'subprocess', self.transport))

    def local_commands(self, arguments, **options):
        if arguments[0] == 'zstd':
            return subprocess.run(arguments, **options)
        self.assertEqual(arguments[:3], ['docker', 'rm', '-f'])

    def replay_fixture(self, arguments, **_):
        self.assertEqual(arguments[:2], ['docker', 'run'])
        mounts = [arguments[index + 1] for index, value in enumerate(arguments) if value == '--mount']
        self.assertTrue(all(value.endswith(',readonly') for value in mounts))
        metadata = next(value for value in mounts if value.endswith(',dst=/provenance.json,readonly'))
        path = Path(metadata.split(',')[1].removeprefix('src='))
        provenance = path.read_bytes()
        stream = self.enterContext(tempfile.TemporaryFile())
        with tarfile.open(fileobj=stream, mode='w') as archive:
            item = tarfile.TarInfo('provenance.json')
            item.size = len(provenance)
            archive.addfile(item, io.BytesIO(provenance))
        stream.seek(0)
        self.engine.stdout = stream
        return self.engine

    def analyze(self, engine='zeek', image=IMAGE, **options):
        research_analyze.analyze(self.chunk, self.output, engine, image, **options)

    def test_engines_get_read_only_inputs_and_publish_provenance(self):
        configuration = self.root / 'engine.yaml'
        rules = self.root / 'rules.rules'
        configuration.write_text('fixture settings')
        rules.write_text('fixture rules')
        for engine, supplied in (('zeek', {}), ('suricata', {'configuration': configuration, 'rules': rules})):
            with self.subTest(engine=engine):
                self.analyze(engine, **supplied)
                arguments = self.transport.Popen.call_args.args[0]
                self.assertEqual(arguments[arguments.index('--network') + 1], 'none')
                self.assertEqual(arguments[arguments.index('--cap-drop') + 1], 'ALL')
                self.assertIn('--read-only', arguments)
                self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o600)
                unpacked = subprocess.check_output(['zstd', '-qdc', self.output])
                with tarfile.open(fileobj=io.BytesIO(unpacked), mode='r:') as archive:
                    provenance = json.load(archive.extractfile('provenance.json'))
                self.assertEqual(provenance['image'], IMAGE)
                self.assertEqual(provenance['attempt_id'], '91')
                self.assertEqual(provenance['capture_sha256'], self.manifest['sha256'])
                for field in ('configuration', 'rules'):
                    expected = sha256(supplied[field].read_bytes()).hexdigest() if field in supplied else None
                    self.assertEqual(provenance[field + '_sha256'], expected)
                self.output.unlink()
        self.engine.kill.assert_not_called()

    def test_invalid_engine_capture_configuration_and_output_are_rejected_before_launch(self):
        for engine, image, options in (('unknown', IMAGE, {}), ('zeek', 'latest', {}),
                                       ('suricata', IMAGE, {}), ('zeek', IMAGE, {'rules': self.capture})):
            with self.subTest(engine=engine, image=image, options=options), self.assertRaises(ValueError):
                self.analyze(engine, image, **options)
        self.output.touch()
        with self.assertRaisesRegex(ValueError, 'new .tar.zst'):
            self.analyze()
        self.output.unlink()
        self.capture.write_bytes(b'corrupted capture')
        with self.assertRaisesRegex(ValueError, 'capture does not match'):
            self.analyze()
        self.metadata.write_bytes(b' ' * (research_analyze.HEADER_LIMIT + 1))
        with self.assertRaisesRegex(ValueError, 'size limit'):
            self.analyze()
        with self.assertRaisesRegex(ValueError, 'regular input file'):
            research_analyze.file_mount(self.root, '/fixture')
        self.transport.Popen.assert_not_called()

    def test_failed_or_interrupted_engine_does_not_publish_an_archive(self):
        self.engine_status = 1
        with self.assertRaisesRegex(RuntimeError, 'analyzer failed'):
            self.analyze()
        self.assertFalse(self.output.exists())
        self.assertEqual(self.transport.run.call_args.args[0][:3], ['docker', 'rm', '-f'])
        self.engine_status = None

        def interrupt_compression(arguments, **options):
            if arguments[0] == 'zstd':
                raise subprocess.TimeoutExpired(arguments, 300)
            return self.local_commands(arguments, **options)

        self.transport.run.side_effect = interrupt_compression
        with self.assertRaises(subprocess.TimeoutExpired):
            self.analyze()
        self.assertFalse(self.output.exists())
        self.assertFalse(any(self.root.glob('.analysis-*')))
        self.engine.kill.assert_called_once()

    def test_cli_passes_options_and_hides_internal_failure_details(self):
        argv = ['--chunk', str(self.chunk), '--output', str(self.output),
                '--engine', 'zeek', '--image', IMAGE]
        with patch.object(research_analyze, 'analyze') as analyze:
            research_analyze.main(argv)
            analyze.assert_called_once_with(self.chunk, self.output, 'zeek', IMAGE, configuration=None, rules=None)
            analyze.side_effect = RuntimeError('private fixture detail')
            with redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as failure:
                research_analyze.main(argv)
            self.assertEqual(failure.exception.code, 1)
            self.assertEqual(stderr.getvalue(), 'Isolated research analysis failed\n')

    def test_module_entrypoint_refuses_a_mutable_engine_image(self):
        result = subprocess.run(
            [sys.executable, '-m', 'heist.monitoring.research_analyze', '--chunk', str(self.chunk),
             '--output', str(self.output), '--engine', 'zeek', '--image', 'latest'],
            capture_output=True, timeout=10,
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, b'', b'Isolated research analysis failed\n'))
        self.assertFalse(self.output.exists())
