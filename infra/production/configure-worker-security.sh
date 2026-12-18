#!/usr/bin/env bash
# Run as root on an Oracle Linux 9 worker. Enabling the timer never starts a patch run.
set -euo pipefail
[[ $EUID == 0 ]]
source /etc/os-release
[[ $ID == ol && ${VERSION_ID%%.*} == 9 ]]
rpm -q dnf-automatic dnf-plugins-core >/dev/null || dnf install -y dnf-automatic dnf-plugins-core
for timer in dnf-automatic{,-install,-download,-notifyonly}.timer; do
  if systemctl is-enabled --quiet "$timer" || systemctl is-active --quiet "$timer"; then
    echo "Review existing $timer before enabling another update schedule." >&2
    exit 1
  fi
done
install -d -m 0755 /usr/local/sbin
cat > /etc/dnf/grocery-security.conf <<'CONF'
[commands]
upgrade_type = security
random_sleep = 0
download_updates = yes
apply_updates = yes
reboot = never

[emitters]
emit_via = stdio

[base]
debuglevel = 1
CONF
cat > /usr/local/sbin/grocery-security <<'RUN'
#!/usr/bin/env bash
set -euo pipefail
export TZ=America/New_York
# Start only in the scheduled hour. Never catch up after daytime boot.
[[ $(date +%H) == 05 ]] || { echo "Outside scheduled hour"; exit 1; }
systemctl is-active --quiet kubelet
systemctl is-active --quiet crio
check_space() {
  local free
  free=$(df -Pk "$1" | awk 'END {print $4}')
  ((free >= $2)) || { echo "Insufficient free space on $1"; exit 1; }
}
check_space / 3145728
check_space /boot 409600
/usr/bin/dnf-automatic /etc/dnf/grocery-security.conf --timer
# Recheck pending reboot even when the latest transaction changed nothing.
result=0
dnf needs-restarting -r || result=$?
case $result in
  0) exit 0 ;;
  1) ;;
  *) exit "$result" ;;
esac
case $(date +%H) in
  05|06|07) logger -t grocery-security 'Security updates require reboot'; sync; systemctl reboot ;;
  *) echo "Reboot deferred until next maintenance window"; exit 1 ;;
esac
RUN
chmod 0755 /usr/local/sbin/grocery-security
restorecon /usr/local/sbin/grocery-security /etc/dnf/grocery-security.conf
cat > /etc/systemd/system/grocery-security.service <<'UNIT'
[Unit]
Description=Apply Oracle Linux security advisories and reboot if required
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/grocery-security
Nice=19
TimeoutStartSec=infinity
UNIT
cat > /etc/systemd/system/grocery-security.timer <<'UNIT'
[Unit]
Description=Nightly worker security maintenance after database backup

[Timer]
OnCalendar=*-*-* 05:35:00 America/New_York
AccuracySec=1min
Persistent=false

[Install]
WantedBy=timers.target
UNIT
bash -n /usr/local/sbin/grocery-security
systemd-analyze verify /etc/systemd/system/grocery-security.{service,timer}
systemctl daemon-reload
systemctl enable --now grocery-security.timer
systemctl is-active grocery-security.timer
systemctl list-timers grocery-security.timer --no-pager
