# Next NAND revision integration

Base: `stage3/ax23-nand` at `bc770922f587a6c5eb0005b889a021e4db58c105`.
Keep this branch separate from main. The published test2 lacks the watchdog
freshness fix. No image was built for this plan.

| Commit | Integration |
|---|---|
| 664fbf316310592ca3dcbeaa7a86fb324b0dced8 | 0029 fail-closed A/B slot agreement and restore-before-index ordering; already in test2 source |
| e17e3ff7fd9e810f09a8c546e1a5d5400e25df5c | 0029 bootconfig label correction; already in test2 source |
| e760850cae9bd112cf7c8c9cd093cec2faea2402 | Host checker rejects failed first-boot scripts |
| ba5cf1717df17642a627ee097cb2aea13036ae84 | Host checker requires pinned board containers |
| b90879e603c9ace11878359cda11441ee1950fc3 | Runtime watchdog requires freshly probed LAN candidates when opted in |
| a9e592601bbd022cfbe319dad53377017759351c | Runtime watchdog handles disappeared neighbours |
| 03e5506724597068cf8f64677337376f4517a4d8 | Matching scoped-neighbour test fixture |
| 05242bdac6e96287e995789b9f03e2ff0ad6a96d | Host provenance report distinguishes integrity and attestation |

0030 fail-closed NAND write handling is already in the base. The watchdog
LAN-client requirement remains opt-in for supervised tests; do not make a
permanently connected client a production requirement. Host checker commits
do not change the image. Preserve the existing 98z/99 radio and NSS defaults,
autoload suppression and fail-closed overlay behavior. Verify radio inactivity
in the effective first-boot configuration, including restored settings.

The local research branch descends from the base and merges cleanly with it
in `git merge-tree --write-tree`. Main has moved separately with an unverified
rfkill button and documentation; do not merge main wholesale. Review any
desired button change independently. No conflicts were found in the base
ancestry check; a different future base requires a new conflict check.

For a future authorized build, use the pinned OpenWrt core
`98b1185d039344553aaf8270d0661cfad4f0a54d`, NSS reference
`13b4ecfdaf944be08f4bc467b88ef5744e155f4d` and the documented pinned feeds.
Record exact feed revisions, config, patch order, board-input hashes and
firmware provenance. Supply locally authorized board data without publishing
it. Check resolved Kconfig, built-in Realtek/tagger, module inventory and
autoload, DTB reservations, first-boot scripts, upgrade scripts and watchdog
policy against the actual sysupgrade. Run the image checker with independently
pinned board hashes and the focused host/namespace suites. Inspect actual
artifact hashes and effective radio isolation. A successful build alone
cannot establish boot, recovery or RF compatibility.

The first upgrade runs the old image's platform script. New ordering cannot
protect that first transition. Follow [the recovery gates](FAMILY-C-RECOVERY-CHECKLIST.md)
and [qualification runbook](FAMILY-C-QUALIFICATION-RUNBOOK.md) before any
owner-authorized persistent test.
