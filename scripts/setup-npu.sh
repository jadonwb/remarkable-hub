#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo $0" >&2
  exit 1
fi

echo "==> Writing /etc/security/limits.d/99-amdxdna.conf"
install -d -m 0755 /etc/security/limits.d
cat > /etc/security/limits.d/99-amdxdna.conf <<'CONF'
* soft memlock unlimited
* hard memlock unlimited
CONF

echo "==> Writing /etc/systemd/user.conf.d/99-memlock.conf and system.conf.d/99-memlock.conf"
install -d -m 0755 /etc/systemd/user.conf.d /etc/systemd/system.conf.d
cat > /etc/systemd/user.conf.d/99-memlock.conf <<'CONF'
[Manager]
DefaultLimitMEMLOCK=infinity
CONF
cp /etc/systemd/user.conf.d/99-memlock.conf /etc/systemd/system.conf.d/99-memlock.conf

echo "==> Updating /etc/default/limine (amd_iommu=off -> amd_iommu=on iommu=pt)"
LIMINE_CFG="/etc/default/limine"
if grep -q 'amd_iommu=off' "$LIMINE_CFG"; then
  cp -a "$LIMINE_CFG" "${LIMINE_CFG}.bak.$(date +%Y%m%d%H%M%S)"
  sed -i 's/amd_iommu=off/amd_iommu=on iommu=pt/g' "$LIMINE_CFG"
  echo "Updated kernel cmdline line:"
  grep 'amd_iommu' "$LIMINE_CFG"
elif grep -q 'amd_iommu=on iommu=pt' "$LIMINE_CFG"; then
  echo "Already configured with amd_iommu=on iommu=pt."
else
  echo "WARNING: Did not find amd_iommu=off in $LIMINE_CFG; please check manually." >&2
fi

echo "==> Running limine-update"
limine-update

echo
echo "Done. Reboot hub-host to activate IOMMU + XDNA 2 NPU + unlimited memlock:"
echo "  sudo reboot"
echo "After reboot, verify with:"
echo "  ulimit -l && ls -la /dev/accel && flm validate"
