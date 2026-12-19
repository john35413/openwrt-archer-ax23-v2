#!/bin/sh
# Scoped regression reproduction for Sply 006a42f readiness predicate.
# This is NOT a replacement for the complete ax23-pbuf.test.sh suite.
set -eu
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
N2H="$T/n2h"
GLUE_STATUS="$T/glue"
WIFI_BOARD=tplink,archer-ax23-v2
# Exact predicate from 006a42f, with fixture N2H path substituted.
nss_core_ready() {
  [ -r "$N2H" ] || return 1
  [ "$WIFI_BOARD" = tplink,archer-ax23-v2 ] || return 0
  [ ! -e "$GLUE_STATUS" ] || grep -q '^phys_if [0-9]*: started' "$GLUE_STATUS" 2>/dev/null
}
check() {
  label="$1"; expect="$2"; got=0
  nss_core_ready || got=$?
  printf '%-28s expected_rc=%s actual_rc=%s ' "$label" "$expect" "$got"
  [ "$got" = "$expect" ] && echo PASS || { echo FAIL; exit 1; }
}
check missing-n2h 1
: > "$N2H"
check absent-glue-status 0  # undesired success, currently accepted upstream
printf '%s\n' 'phys_if 1: armed dev=eth0' > "$GLUE_STATUS"; check armed-only 1
printf '%s\n' 'phys_if 1: started dev=eth0' > "$GLUE_STATUS"; check started 0
printf '%s\n' 'phys_if 1: unstarted dev=eth0' > "$GLUE_STATUS"; check unstarted 1
printf '%s\n' 'phys_if 1: startedness dev=eth0' > "$GLUE_STATUS"; check startedness-prefix 0  # undesired match
rm "$GLUE_STATUS"; WIFI_BOARD=other,board; check other-board 0
