#!/usr/bin/env python3
"""Check container integrity without treating attestation as compatibility proof."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

EXPECTED = {
    'IPQ5018': ('f4fa2571f65ad06308add624cca5393aabbf344d562c5b0d8d8df25deb7598ff', 36),
    'QCN6122': ('eaed9cac33f2f49f0a5514c8bdbba1aa3f534540c7630dcb22eb36cc66347e8f', 96),
}
MAGIC = b'QCA-ATH11K-BOARD\0'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def ies(data, offset=0):
    while offset < len(data):
        if len(data) - offset < 8:
            raise ValueError('truncated IE header')
        kind, size = struct.unpack_from('<II', data, offset)
        offset += 8
        end = offset + ((size + 3) & ~3)
        if end > len(data):
            raise ValueError('truncated IE data')
        yield kind, data[offset:offset + size]
        offset = end


def board_payload(data, board_id):
    if not data.startswith(MAGIC):
        raise ValueError('invalid board container magic')
    prefix = 'bus=ahb,qmi-chip-id=0,qmi-board-id='
    expected = {f'{prefix}{i},variant=TP-Link-Archer-AX23-v2' for i in (255, board_id)}
    boards = {}
    for kind, body in ies(data, (len(MAGIC) + 3) & ~3):
        if kind != 0:
            raise ValueError('unexpected top-level IE')
        fields = list(ies(body))
        if [k for k, _ in fields] != [0, 1]:
            raise ValueError('expected one name followed by one data IE')
        name = fields[0][1].decode('ascii')
        if name in boards or name not in expected or len(fields[1][1]) != 131072:
            raise ValueError('duplicate, unexpected name or invalid payload size')
        boards[name] = fields[1][1]
    if set(boards) != expected or len(set(boards.values())) != 1:
        raise ValueError('missing or inconsistent AX23 aliases')
    return next(iter(boards.values()))


def inspect(radio, container, reproduced=None):
    expected_hash, board_id = EXPECTED[radio]
    data = container.read_bytes()
    digest = sha(data)
    payload = board_payload(data, board_id)
    result = {
        'container_sha256': digest,
        'container_integrity': 'VERIFIED' if digest == expected_hash else 'MISMATCH',
        'payload_sha256': sha(payload),
        'maintainer_attestation': ('OWN_UNIT_ART_SLICES_REPACKED' if digest == expected_hash
                                   else 'NO_MATCHING_ATTESTATION'),
        'independent_derivation': 'UNVERIFIED',
        'cross_device_compatibility': 'UNVERIFIED',
        'regional_compatibility': 'UNVERIFIED',
    }
    if reproduced is not None:
        result['independent_derivation'] = ('CONTAINER_MATCH' if reproduced.read_bytes() == data
                                           else 'MISMATCH')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for radio in EXPECTED:
        parser.add_argument('--' + radio.lower(), type=Path, required=True)
        parser.add_argument('--reproduced-' + radio.lower(), type=Path,
                            help='independently rebuilt container; provenance must be established separately')
    args = parser.parse_args(argv)
    try:
        results = {radio: inspect(radio, getattr(args, radio.lower()),
                                  getattr(args, 'reproduced_' + radio.lower())) for radio in EXPECTED}
    except (OSError, ValueError, UnicodeError) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2))
    return int(any(r['container_integrity'] != 'VERIFIED' or r['independent_derivation'] == 'MISMATCH'
                   for r in results.values()))


if __name__ == '__main__':
    sys.exit(main())
