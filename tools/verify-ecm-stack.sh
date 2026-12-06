#!/bin/bash
# Read-only verification of the compiled NSS + ECM + Wi-Fi kmod stack.
# Checks kernel config, vermagic, unresolved symbols, module dependencies, packaging and ECM start ownership.
# Usage: verify-ecm-stack.sh <openwrt-tree>   (run as the build user; writes only a temp dir)
C=${1:?usage: verify-ecm-stack.sh <openwrt-tree>}; cd "$C" || exit 1
export PATH=$C/staging_dir/host/bin:/usr/bin:/bin LC_ALL=C
T=build_dir/target-aarch64_cortex-a53_musl/linux-qualcommax_ipq50xx
K=$T/linux-6.18.55
NM=$(ls staging_dir/toolchain-*/bin/*-nm | head -1)
W=$(mktemp -d)
echo "== $(date -Is) verify ECM stack in $C"
echo "== kernel config (want EVENTS=y, DSCPREMARK_EXT=y, CT_NETLINK=m)"
grep -E '^(# )?CONFIG_(NF_CONNTRACK|NF_CONNTRACK_EVENTS|NF_CONNTRACK_DSCPREMARK_EXT|NF_CT_NETLINK|NF_CONNTRACK_MARK|NF_CONNTRACK_TIMEOUT|NETFILTER_NETLINK_GLUE_CT|BRIDGE_NETFILTER|PPPOE|RPS)[ =]' $K/.config
echo "== OpenWrt package selection"
grep -E '^CONFIG_PACKAGE_(kmod-qca-nss-ecm|kmod-nf-conntrack-netlink|nss-tools-dwmac|kmod-qca-nss-drv|kmod-qca-nss-drv-vlan-mgr|kmod-qca-dwmac-nss|kmod-qca-dsa-nss|kmod-ath11k|kmod-ath11k-ahb)=|^CONFIG_(NSS_DRV_(PPPOE|VIRT_IF|IPV6|VLAN|WIFIOFFLOAD)_ENABLE|ATH11K_NSS_SUPPORT|PACKAGE_MAC80211_NSS_SUPPORT)=' .config
echo "== kernel release / vermagic"
REL=$(cat $K/include/config/kernel.release); echo "kernel.release=$REL"
# every module this stack ships, from the package install dirs (what an image would contain)
find $T -path '*/ipkg-*/*' -name '*.ko' \( -path '*kmod-qca-nss*' -o -path '*kmod-qca-dwmac-nss*' -o -path '*kmod-qca-dsa-nss*' \
  -o -path '*kmod-ath11k*' -o -path '*kmod-qcom-qmi-helpers*' -o -path '*kmod-mac80211*' -o -path '*kmod-cfg80211*' -o -path '*kmod-nf-conntrack*' -o -path '*kmod-nf-conntrack-netlink*' \) 2>/dev/null | sort > $W/kos
find $K -path '*/net/netfilter/*' \( -name 'nf_conntrack.ko' -o -name 'nf_conntrack_netlink.ko' \) >> $W/kos
# in-kernel providers the stack links against (QMI for ath11k, PPP for ECM)
find $K \( -name 'qmi_helpers.ko' -o -name 'ppp_generic.ko' -o -name 'pppoe.ko' -o -name 'nfnetlink.ko' \) >> $W/kos
echo "modules found: $(wc -l < $W/kos)"
: > $W/vm
while read -r m; do
  v=$(strings "$m" | sed -n 's/^vermagic=//p' | head -1); n=$(strings "$m" | sed -n 's/^name=//p' | head -1)
  d=$(strings "$m" | sed -n 's/^depends=//p' | head -1)
  printf '%-28s vermagic="%s" depends=%s\n' "${n:-$(basename $m .ko)}" "$v" "$d"; echo "$v" >> $W/vm
done < $W/kos
echo "distinct vermagic strings: $(sort -u $W/vm | wc -l) ($(sort -u $W/vm | tr '\n' '|'))"
echo "== symbol resolution (provider = kernel Module.symvers + every module above)"
OC=$(ls staging_dir/toolchain-*/bin/*-objcopy | head -1)
# module exports = the names in each module's __ksymtab_strings section (nm shows them as local 't')
exports() { "$OC" -O binary --only-section=__ksymtab_strings "$1" $W/ks 2>/dev/null && tr '\0' '\n' < $W/ks | grep -v '^$'; }
{ awk '{print $2}' $K/Module.symvers; while read -r m; do exports "$m"; done < $W/kos; } | sort -u > $W/provided
echo "provided symbols: $(wc -l < $W/provided) (kernel $(wc -l < $K/Module.symvers))"
for want in ecm qca-nss-drv qca-nss-vlan qca-dwmac-nss qca_dsa_nss qca-dsa-nss ath11k ath11k_ahb nf_conntrack_netlink; do
  m=$(grep -E "/${want}\.ko$" $W/kos | head -1); [ -n "$m" ] || continue
  $NM -u "$m" | awk '{print $2}' | sort -u > $W/und
  printf '%-22s undefined=%-4s unresolved=%s %s\n' "$want" "$(wc -l < $W/und)" "$(comm -23 $W/und $W/provided | wc -l)" "$(comm -23 $W/und $W/provided | head -5 | tr '\n' ' ')"
done
E=$(grep '/ecm\.ko$' $W/kos | head -1)
echo "ecm.ko: $E"
echo "ecm imports from nf_conntrack events API: $($NM -u $E | grep -cE 'nf_conntrack_(register|unregister)_notifier|nf_ct_ext_add|nf_conntrack_eventmask_report|nf_ct_deliver_cached_events')"
$NM -u $E | grep -E 'nf_conntrack_(register|unregister)_notifier' | sed 's/^/  /'
echo "ecm symbols referring to the NSS front end: $($NM $E | grep -c ' ecm_nss_')"
echo "== modinfo depends of ecm resolvable among shipped modules"
for d in $(strings $E | sed -n 's/^depends=//p' | tr ',' ' '); do
  if grep -qE "/${d}\.ko$|/$(echo $d | tr _ -)\.ko$" $W/kos || [ -f "$(find $K -name "${d}.ko" | head -1)" ]; then echo "  $d: present"; else echo "  $d: MISSING"; fi
done
echo "== packaging (install dirs)"
for p in kmod-qca-nss-ecm kmod-nf-conntrack-netlink nss-tools-dwmac kmod-qca-nss-drv-vlan-mgr kmod-qca-dsa-nss kmod-qca-dwmac-nss kmod-ath11k; do
  d=$(find $T -maxdepth 4 -type d -path "*/ipkg-*/$p" | head -1)
  [ -n "$d" ] || d=$(find build_dir/target-aarch64_cortex-a53_musl -maxdepth 3 -type d -path "*/ipkg-*/$p" | head -1)
  [ -n "$d" ] || { echo "-- $p: NO install dir"; continue; }
  echo "-- $p: $(find $d -type f | wc -l) files"; (cd $d && find . -type f | sort | sed 's/^/   /' | grep -vE '\.(js|json)$' | head -25)
done
echo "== built package files"
find bin -name '*.apk' 2>/dev/null | grep -E 'qca-nss-ecm|nf-conntrack-netlink|nss-tools-dwmac|vlan-mgr|dsa-nss|dwmac-nss|kmod-ath11k' | sed 's/^/   /'
echo "== ECM start ownership"
EI=$(find $T -path '*/ipkg-*/kmod-qca-nss-ecm/etc/init.d/qca-nss-ecm' | head -1); : ${EI:=/dev/null}
echo "qca-nss-ecm init: START line: $(grep -c '^START=' $EI) (want 0)"
echo "modules.d autoload for ecm: $(find $T -path '*/ipkg-*/kmod-qca-nss-ecm/etc/modules.d/*' | wc -l) (want 0)"
DU=$(find build_dir/target-aarch64_cortex-a53_musl -path '*/ipkg-*/nss-tools-dwmac/usr/sbin/nss-dwmac-up' | head -1); echo "nss-dwmac-up: ${DU:-NOT FOUND}"; : ${DU:=/dev/null}
echo "nss-dwmac-up loads ECM: $(grep -c 'modprobe ecm front_end_selection=1' $DU) (want 1)"
PB=$(find $T -path '*/ipkg-*/kmod-ath11k/etc/init.d/qca-nss-pbuf' | head -1); : ${PB:=/dev/null}
echo "kmod-ath11k qca-nss-pbuf leaves ECM to nss-dwmac-up: $(grep -c 'ECM start left to nss-dwmac-up' $PB) (want 1)"
grep -n 'modprobe ecm\|qca-nss-ecm start\|/etc/init.d/qca-nss-ecm' $PB | sed 's/^/   pbuf: /'
echo "other ECM loaders in shipped files:"
grep -rlE 'modprobe ecm|insmod ecm|qca-nss-ecm (start|restart)' $(find build_dir/target-aarch64_cortex-a53_musl -maxdepth 4 -type d -path '*/ipkg-*/*' 2>/dev/null) /dev/null 2>/dev/null | sed "s#$T/##" | sort -u | sed 's/^/   /'
rm -rf $W
echo "== done"
