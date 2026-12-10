#!/usr/bin/env python3
"""Exercise the prepared ath11k TX resource helpers with a bounded IDR substitute."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


def extract(source, name):
    match = re.search(r"(?m)^[^\n]*\b" + name + r"\([^;{]+\)\n\{.*?^\}", source, re.S)
    return match.group(0) if match else None


def check_inline_idr(source, tx):
    """Validate the backports-7.2 form where IDR reservation is inline in TX."""
    ordered = (
        "find_first_zero_bit(tx_ring->idrs, DP_TX_IDR_SIZE(ab))",
        "idr >= DP_TX_IDR_SIZE(ab)",
        "tx_ring->tx_idr_full++",
        "ab->soc_stats.tx_err.idr_na[tcl_ring_id]++",
        "return -ENOSPC",
        "set_bit(idr, tx_ring->idrs)",
        "tx_ring->idr_pool[idr].buf = skb",
        "tx_ring->tx_ids_used++",
        "tx_ring->tx_ids_peak = max(tx_ring->tx_ids_peak, tx_ring->tx_ids_used)",
    )
    positions = []
    cursor = 0
    for item in ordered:
        pos = tx.find(item, cursor)
        assert pos >= 0, f"inline IDR source marker missing or out of order: {item}"
        positions.append(pos)
        cursor = pos + len(item)
    assert source.count("clear_bit(msdu_id, tx_ring->idrs)") >= 3, \
        "completion/drop cleanup no longer clears reserved TX IDs"
    assert source.count("tx_ring->tx_ids_used--") >= 3, \
        "completion/drop cleanup no longer balances pending TX ID count"


def publication_events(tx):
    # The failure branch also calls access_end; only the last invocation
    # publishes the successful descriptor.
    events = {
        "inspect_skb();": tx.index("ath11k_dbg_dump("),
        "pending++;": tx.index("atomic_inc(&ar->dp.num_tx_pending)"),
        "complete_from_peer_cpu();": tx.rindex("ath11k_hal_srng_access_end("),
    }
    return "\n".join(sorted(events, key=events.get))


STUBS = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#define GFP_ATOMIC 0
#define CAP 4094
#define max(a,b) ((a) > (b) ? (a) : (b))
struct sk_buff { unsigned int ac; };
struct idr { struct sk_buff *slots[CAP]; bool fail_once; };
struct dp_tx_ring {
	struct idr txbuf_idr;
	unsigned int tx_idr_lock, tx_ids_used, tx_ids_peak, tx_idr_full, tx_idr_other;
};
#define spin_lock_bh(lock) assert((*lock)++ == 0)
#define spin_unlock_bh(lock) assert(--(*lock) == 0)
static int idr_alloc(struct idr *ids, struct sk_buff *skb, int first,
		     int limit, int flags)
{
	if (ids->fail_once) {
		ids->fail_once = false;
		return -ENOMEM;
	}
	for (int i = first; i < limit; i++)
		if (!ids->slots[i]) {
			ids->slots[i] = skb;
			return i;
		}
	return -ENOSPC;
}
static struct sk_buff *idr_remove(struct idr *ids, int id)
{
	struct sk_buff *skb = NULL;
	if (id >= 0 && id < CAP) {
		skb = ids->slots[id];
		ids->slots[id] = NULL;
	}
	return skb;
}
static bool skb_live = true;
static int pending;
static void inspect_skb(void) { assert(skb_live); }
static void complete_from_peer_cpu(void)
{
	/* A completion immediately after the doorbell is observable. */
	assert(skb_live && pending == 1);
	skb_live = false;
	pending--;
}
"""

SCENARIOS = r"""
static void rings(void)
{
	struct dp_tx_ring a = {}, b = {};
	struct sk_buff frames[CAP];
	struct sk_buff radio_b = {.ac = 3};

	assert(ath11k_dp_tx_idr_alloc(&b, &radio_b, CAP) == 0);
	for (int cycle = 0; cycle < 3; cycle++) {
		for (int i = 0; i < CAP; i++) {
			frames[i].ac = i % 4;
			assert(ath11k_dp_tx_idr_alloc(&a, &frames[i], CAP) == i);
		}
		assert(a.tx_ids_used == CAP && a.tx_ids_peak == CAP);
		for (int i = 0; i < 10; i++)
			assert(ath11k_dp_tx_idr_alloc(&a, &frames[0], CAP) == -ENOSPC);
		assert(a.tx_idr_full == (cycle + 1) * 10);
		assert(!ath11k_dp_tx_idr_remove(&a, CAP + 1));
		assert(a.tx_ids_used == CAP && b.tx_ids_used == 1);

		/* Delay one completion. Already returned IDs are available to TX. */
		for (int i = 1; i < CAP; i++)
			assert(ath11k_dp_tx_idr_remove(&a, i) == &frames[i]);
		assert(a.tx_ids_used == 1 && a.txbuf_idr.slots[0] == &frames[0]);
		assert(!ath11k_dp_tx_idr_remove(&a, 1));
		a.txbuf_idr.fail_once = true;
		assert(ath11k_dp_tx_idr_alloc(&a, &frames[1], CAP) == -ENOMEM);
		assert(a.tx_idr_other == cycle + 1 && a.tx_ids_used == 1);
		assert(ath11k_dp_tx_idr_alloc(&a, &frames[1], CAP) == 1);
		/* DMA/encapsulation enqueue failure releases the reserved ID. */
		assert(ath11k_dp_tx_idr_remove(&a, 1) == &frames[1]);
		assert(ath11k_dp_tx_idr_remove(&a, 0) == &frames[0]);
		assert(!a.tx_ids_used && a.tx_ids_peak == CAP && b.tx_ids_used == 1);
	}
	assert(ath11k_dp_tx_idr_remove(&b, 0) == &radio_b && !b.tx_ids_used);
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dp_tx", type=Path)
    parser.add_argument("--expect-publication-race", action="store_true")
    args = parser.parse_args()
    source = args.dp_tx.read_text()
    tx = extract(source, "ath11k_dp_tx")
    if tx is None:
        raise SystemExit("missing driver definition: ath11k_dp_tx")
    events = publication_events(tx)
    scenario = STUBS
    inline_idr = False
    if not args.expect_publication_race:
        alloc = extract(source, "ath11k_dp_tx_idr_alloc")
        remove = extract(source, "ath11k_dp_tx_idr_remove")
        if alloc and remove:
            scenario += alloc + remove + SCENARIOS
            ring_check = "rings();\n"
        else:
            check_inline_idr(source, tx)
            inline_idr = True
            ring_check = ""
    scenario += "\nint main(void) {\n"
    if not args.expect_publication_race:
        scenario += ring_check
    scenario += events + "\nassert(!skb_live && !pending); return 0; }\n"
    with tempfile.TemporaryDirectory() as work:
        source_path = Path(work, "test.c")
        test = Path(work, "test")
        source_path.write_text(scenario)
        subprocess.run(["cc", "-std=gnu11", "-O2", str(source_path), "-o", str(test)], check=True)
        result = subprocess.run([str(test)], cwd=work, capture_output=True, text=True)
    if args.expect_publication_race:
        assert result.returncode != 0 and "pending == 1" in result.stderr, result.stderr
        print("PASS baseline allows completion before accounting")
    else:
        assert result.returncode == 0, result.stderr
        if inline_idr:
            print("PASS compiled source IDR bounds/accounting markers and completion-order model")
        else:
            print("PASS IDR exhaustion, allocator failure, cleanup, two rings and immediate completion")


if __name__ == "__main__":
    main()
