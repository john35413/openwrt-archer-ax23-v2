import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('provenance', ROOT / 'tools/nand/check_board_provenance.py')
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def ie(kind, data):
    return struct.pack('<II', kind, len(data)) + data + bytes(-len(data) % 4)


def fixture(ids=(255, 36), payload=bytes(131072)):
    return checker.MAGIC + bytes(-len(checker.MAGIC) % 4) + b''.join(
        ie(0, ie(0, f'bus=ahb,qmi-chip-id=0,qmi-board-id={i},variant=TP-Link-Archer-AX23-v2'.encode())
           + ie(1, payload)) for i in ids)


class BoardProvenanceTest(unittest.TestCase):
    def test_scoped_payload(self):
        self.assertEqual(len(checker.board_payload(fixture(), 36)), 131072)
        self.assertEqual(len(checker.board_payload(fixture((255, 96)), 96)), 131072)

    def test_invalid_aliases_and_truncation(self):
        for data in (fixture((255, 255)), fixture((255, 96)), fixture()[:-1], fixture(payload=b'x')):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                checker.board_payload(data, 36)

    def test_unmatched_hash_never_inherits_attestation(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'board'; f.write_bytes(fixture())
            other = Path(d) / 'other'; other.write_bytes(b'wrong')
            result = checker.inspect('IPQ5018', f, other)
            self.assertEqual(result['container_integrity'], 'MISMATCH')
            self.assertEqual(result['maintainer_attestation'], 'NO_MATCHING_ATTESTATION')
            self.assertEqual(result['independent_derivation'], 'MISMATCH')
            self.assertEqual(result['cross_device_compatibility'], 'UNVERIFIED')
            self.assertEqual(result['regional_compatibility'], 'UNVERIFIED')

    def test_no_reproduction_is_not_verified(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'board'; f.write_bytes(fixture())
            self.assertEqual(checker.inspect('IPQ5018', f)['independent_derivation'], 'UNVERIFIED')


if __name__ == '__main__':
    unittest.main()
