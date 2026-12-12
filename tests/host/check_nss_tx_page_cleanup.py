#!/usr/bin/env python3
"""Exercise the actual NSS cleanup body with partial and repeated cleanup."""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
args = parser.parse_args()
source = args.source.read_text()
start = source.index("static void ath11k_nss_tx_desc_mem_free(")
body = source[start:source.index("\n}", start) + 2]
fixture = """
#include <stddef.h>
#include <assert.h>
#define ATH11K_NSS_MAX_NUMBER_OF_PAGE 3
#define ath11k_dbg(...) ((void)0)
struct pages { unsigned long tx_desc_paddr[3], tx_desc_size[3]; void *tx_desc_vaddr[3]; };
struct ath11k_base { void *dev; struct pages nss; };
static int page, releases;
static void dma_free_coherent(void *dev, unsigned long bytes, void *cpu, unsigned long dma) {
    assert(!dev && bytes == 4096 && cpu == &page && dma == 0);
    releases++;
}
"""
scenario = """
int main(void) {
    struct ath11k_base ab = {0};
    ab.nss.tx_desc_vaddr[1] = &page;
    ab.nss.tx_desc_size[1] = 4096;
    ab.nss.tx_desc_paddr[2] = ~0UL; /* no CPU allocation */
    ath11k_nss_tx_desc_mem_free(&ab);
    ath11k_nss_tx_desc_mem_free(&ab);
    return releases != 1 || ab.nss.tx_desc_vaddr[1] != NULL;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    (path / "test.c").write_text(fixture + body + scenario)
    subprocess.run(["cc", "-Wall", "-Werror", str(path / "test.c"), "-o", str(path / "check")], check=True)
    subprocess.run([str(path / "check")], check=True)
