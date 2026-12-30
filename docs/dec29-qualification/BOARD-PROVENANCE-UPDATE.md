# Board provenance update

Published test2 SHA-256: `9e26b15b49bbc93b13ffdc85d2642843ce524df898e2259ead4c99ca0132105c`.
The artifact was rehashed and its squashfs board containers independently
extracted for the new checker. Results:

| Radio | Container SHA-256 | Integrity |
|---|---|---|
| IPQ5018 | f4fa2571f65ad06308add624cca5393aabbf344d562c5b0d8d8df25deb7598ff | Matches reported hash |
| QCN6122 | eaed9cac33f2f49f0a5514c8bdbba1aa3f534540c7630dcb22eb36cc66347e8f | Matches reported hash |

| Evidence dimension | Status |
|---|---|
| Container integrity and AX23 alias structure | VERIFIED against reported hashes |
| Derivation from builder's own ART | MAINTAINER-ATTESTED |
| Independent reproduction from original inputs | UNVERIFIED |
| Cross-device compatibility | UNVERIFIED |
| Regional compatibility | UNVERIFIED |

The previous signed-template comparison remains valid as a byte comparison
of payloads, with 25/93 differences. It does not establish corruption,
incompatibility or what those bytes mean. The attestation clarifies their
claimed source. No private ART or raw calibration is needed for this review.

`tools/nand/check_board_provenance.py --ipq5018 FILE --qcn6122 FILE`
checks the exact published containers. Optional `--reproduced-ipq5018` and
`--reproduced-qcn6122` compare independently generated containers. A match
establishes byte equality only. The operator must independently establish the
input and derivation provenance; comparing a file to itself proves nothing.
The existing full-image checker remains a separate gate.

Run `python -m unittest discover -s tests/host -p test_ax23_board_provenance.py`
for the focused synthetic structural and negative-control tests.
