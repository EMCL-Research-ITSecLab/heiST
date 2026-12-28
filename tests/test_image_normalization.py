"""Check normalization and publication with a fixture converter and real files."""
import io
import json
import os
from pathlib import Path
import stat
import struct
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from heist.artifacts import normalize
from heist.artifacts.ova import InvalidOva, inspect_envelope
from heist.files import sha256
from tests.test_ova_envelope import XML

WORKER = (1500, 1501)
CAPACITY = 1024**3


def header():
    data = bytearray(104)
    struct.pack_into('>4sIQIIQI', data, 0, b'QFI\xfb', 3, 0, 0, 16, CAPACITY, 0)
    return data


class ImageNormalizationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / 'fixture.ova'
        self.cache = self.root / 'cache'
        with tarfile.open(self.source, 'w', format=tarfile.USTAR_FORMAT) as archive:
            for name, value in (('fixture.ovf', XML.replace(b'capacity="10"', b'capacity="1"')),
                                ('disk.vmdk', b'disk')):
                member = tarfile.TarInfo(name)
                member.size = len(value)
                archive.addfile(member, io.BytesIO(value))

        operations = SimpleNamespace(O_RDONLY=os.O_RDONLY, O_DIRECTORY=os.O_DIRECTORY,
                                     open=os.open, fsync=os.fsync, close=os.close, rename=os.rename,
                                     geteuid=Mock(return_value=0), getegid=os.getegid, chown=Mock())
        self.enterContext(patch.object(normalize, 'os', operations))
        self.privileged = operations
        self.convert = self.enterContext(patch.object(normalize, 'subprocess'))
        self.convert.run.side_effect = self.converter
        self.space = self.enterContext(patch.object(normalize.shutil, 'disk_usage'))
        self.space.return_value.free = CAPACITY * 3

    def converter(self, command, **options):
        inputs, outputs, specification = map(Path, command[-3:])
        value = json.loads(specification.read_text())
        self.assertEqual(value['disks'], [{'name': 'disk.vmdk', 'capacity': CAPACITY}])
        self.assertEqual((value['uid'], value['gid']), WORKER)
        self.assertEqual((inputs / 'disk.vmdk').read_bytes(), b'disk')
        self.assertEqual(stat.S_IMODE((inputs / 'disk.vmdk').stat().st_mode), 0o444)
        self.assertIn('--net', command)
        self.assertIn('--kill-child', command)
        self.assertTrue(options['check'])
        (outputs / 'disk0.qcow2').write_bytes(header())
        return SimpleNamespace(stdout=json.dumps({'schema': 1, 'disks': [
            {'name': 'disk0.qcow2', 'capacity': CAPACITY},
        ]}).encode())

    def normalize(self, worker=WORKER):
        return normalize.normalize(self.source, self.cache, worker=worker)

    def test_publishes_private_verified_receipt_and_reuses_identical_input(self):
        with patch('heist.artifacts.conversion_account.account',
                   return_value=SimpleNamespace(pw_uid=WORKER[0], pw_gid=WORKER[1])):
            directory, receipt = self.normalize(worker=None)
        self.assertEqual(directory, self.cache / sha256(self.source))
        disk = directory / 'disk0.qcow2'
        self.assertEqual(stat.S_IMODE(disk.stat().st_mode), 0o600)
        self.assertEqual(receipt['disks'], [{'name': disk.name, 'capacity': CAPACITY, 'sha256': sha256(disk)}])
        self.assertEqual(self.normalize(), (directory, receipt))
        self.convert.run.assert_called_once()
        (directory / 'disk0.qcow2').write_bytes(b'tampered')
        with self.assertRaisesRegex(InvalidOva, 'checksum differs'):
            self.normalize()
        self.convert.run.assert_called_once()

    def test_rejects_non_privileged_callers_and_unsafe_worker_or_input(self):
        self.privileged.geteuid.return_value = 1000
        with self.assertRaisesRegex(ValueError, 'privileged isolated worker'):
            self.normalize()
        self.privileged.geteuid.return_value = 0
        for worker in ((1500,), (1500, 0), (1500, '1501')):
            with self.subTest(worker=worker), self.assertRaisesRegex(ValueError, 'unprivileged disk worker'):
                self.normalize(worker)
        original = self.source.rename(self.root / 'original.ova')
        self.source.symlink_to(original)
        with self.assertRaisesRegex(InvalidOva, 'regular file'):
            self.normalize()
        self.source.unlink()
        with self.assertRaisesRegex(InvalidOva, 'regular file'):
            self.normalize()
        self.convert.run.assert_not_called()

    def test_rejects_low_space_changed_source_and_short_extraction(self):
        self.space.return_value.free = 0
        with self.assertRaisesRegex(InvalidOva, 'Insufficient'):
            self.normalize()
        self.space.return_value.free = CAPACITY * 3
        with patch.object(normalize, 'sha256', side_effect=['original', 'changed']):
            with self.assertRaisesRegex(InvalidOva, 'changed during conversion preparation'):
                self.normalize()
        envelope = inspect_envelope(self.source)
        disk = envelope.disks[0]
        bad_member = SimpleNamespace(offset=self.source.stat().st_size, name=disk.member.name,
                                     size=disk.member.size)
        with patch.object(normalize, 'inspect_envelope', return_value=SimpleNamespace(disks=[
            SimpleNamespace(member=bad_member, declared_capacity=CAPACITY),
        ])):
            with self.assertRaisesRegex(InvalidOva, 'changed during extraction'):
                self.normalize()
        self.convert.run.assert_not_called()
        self.assertFalse(any(self.cache.glob('.normalize-*')))

    def test_rejected_worker_reports_and_outputs_leave_no_published_cache(self):
        def substitute(command, *, variant, **options):
            result = self.converter(command, **options)
            disk = Path(command[-2]) / 'disk0.qcow2'
            if variant == 'oversized report':
                result.stdout = b' ' * 65537
            elif variant == 'wrong report':
                result.stdout = b'{}'
            elif variant == 'missing':
                disk.unlink()
            elif variant == 'symlink':
                disk.unlink()
                disk.symlink_to(self.source)
            elif variant == 'oversized disk':
                with disk.open('ab') as stream:
                    stream.truncate(CAPACITY * 2)
            else:
                disk.write_bytes(b'wrong format')
            return result

        for variant in ('oversized report', 'wrong report', 'missing', 'symlink', 'oversized disk', 'wrong format'):
            with self.subTest(variant=variant):
                self.convert.run.side_effect = lambda command, **options: substitute(command, variant=variant, **options)
                with self.assertRaises(InvalidOva):
                    self.normalize()
                self.assertFalse((self.cache / sha256(self.source)).exists())
                self.assertFalse(any(self.cache.glob('.normalize-*')))

    def test_receipt_identity_disk_names_and_count_are_checked(self):
        directory, receipt = self.normalize()
        link = self.root / 'cache-link'
        link.symlink_to(directory, target_is_directory=True)
        with self.assertRaisesRegex(InvalidOva, 'symlink'):
            normalize.verify(link, receipt['source_sha256'])
        with self.assertRaisesRegex(InvalidOva, 'receipt differs'):
            normalize.verify(directory, 'wrong digest')
        for disks, expected in (([], 'disk count'), ([receipt['disks'][0] | {'name': 'other.qcow2'}], 'disk name')):
            with self.subTest(disks=disks):
                (directory / 'receipt.json').write_text(json.dumps(receipt | {'disks': disks}))
                with self.assertRaisesRegex(InvalidOva, expected):
                    normalize.verify(directory, receipt['source_sha256'])
        (directory / 'receipt.json').write_text(json.dumps(receipt))
        disk = directory / 'disk0.qcow2'
        disk.unlink()
        disk.symlink_to(self.source)
        with self.assertRaisesRegex(InvalidOva, 'checksum differs'):
            normalize.verify(directory, receipt['source_sha256'])

    def test_qcow2_header_rejects_unsupported_versions_sizes_and_features(self):
        path = self.root / 'disk.qcow2'
        for layout, offset, value, reason in (
            ('>I', 4, 2, 'unsupported size'),
            ('>Q', 8, 24, 'unsupported size'),
            ('>I', 16, 1, 'unsupported size'),
            ('>I', 20, 8, 'unsupported size'),
            ('>Q', 24, CAPACITY * 2, 'unsupported size'),
            ('>I', 32, 1, 'unsupported size'),
            ('>Q', 72, 1, 'incompatible features'),
        ):
            with self.subTest(offset=offset):
                data = header()
                struct.pack_into(layout, data, offset, value)
                path.write_bytes(data)
                with self.assertRaisesRegex(InvalidOva, reason):
                    normalize.qcow_header(path, CAPACITY)
        path.write_bytes(b'not qcow'.ljust(104, b' '))
        with self.assertRaisesRegex(InvalidOva, 'not QCOW2'):
            normalize.qcow_header(path, CAPACITY)
