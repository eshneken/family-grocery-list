#!/usr/bin/env bash
# Run as root on an Oracle Linux 9 worker. Enabling the timer never starts a patch run.
set -euo pipefail
[[ $EUID == 0 ]]
source /etc/os-release
[[ $ID == ol && ${VERSION_ID%%.*} == 9 ]]
rpm -q dnf-plugins-core >/dev/null || dnf install -y dnf-plugins-core
for timer in dnf-automatic{,-install,-download,-notifyonly}.timer; do
  if systemctl is-enabled --quiet "$timer" || systemctl is-active --quiet "$timer"; then
    echo "Review existing $timer before enabling another update schedule." >&2
    exit 1
  fi
done
install -d -m 0755 /usr/local/sbin /var/lib/grocery-security
cat > /usr/local/sbin/grocery-security <<'RUN'
#!/usr/bin/env bash
set -euo pipefail
export TZ=America/New_York
# Start only in the scheduled hour. Never catch up after daytime boot.
case $(date +%H) in
  02|03) ;;
  *) echo "Outside scheduled hours"; exit 1 ;;
esac
today=$(date +%F)
stamp=/var/lib/grocery-security/last-upgrade

systemctl is-active --quiet kubelet
systemctl is-active --quiet crio
check_space() {
  local free
  free=$(df -Pk "$1" | awk 'END {print $4}')
  ((free >= $2)) || { echo "Insufficient free space on $1"; exit 1; }
}
check_space / 3145728
check_space /boot 409600
if [[ ! -f $stamp || $(cat "$stamp") != "$today" ]]; then
  /usr/bin/dnf --refresh --assumeyes upgrade
  printf '%s\n' "$today" > "$stamp"
fi

# Recheck after a no-op upgrade, a deferred reboot or a failed reboot request.
result=0
hint=$(LC_ALL=C /usr/bin/dnf --disablerepo='*' needs-restarting -r) || result=$?
printf '%s\n' "$hint"
case $result in
  0) exit 0 ;;
  1) grep -qi 'reboot is required' <<<"$hint" || exit 1 ;;
  *) exit "$result" ;;
esac

sync
# The 09:00 UTC backup can start up to one hour late and run for 30 minutes.
# Allow five extra minutes on either side of that interval.
case $(date -u +%H%M) in
  085[5-9]|09[0-5][0-9]|10[0-2][0-9]|103[0-4]) echo "Reboot deferred for the database backup window"; exit 0 ;;
esac
logger -t grocery-security 'Worker updates require reboot'
case $(date +%H) in
  02|03|04) systemctl reboot ;;
  *) echo "Reboot deferred until the next maintenance window" ;;
esac
RUN
chmod 0755 /usr/local/sbin/grocery-security
restorecon /usr/local/sbin/grocery-security /var/lib/grocery-security
cat > /etc/systemd/system/grocery-security.service <<'UNIT'
[Unit]
Description=Apply Oracle Linux package updates and reboot if required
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
Description=Nightly worker package maintenance

[Timer]
OnCalendar=*-*-* 02:15:00 America/New_York
OnCalendar=*-*-* 03:15:00 America/New_York
AccuracySec=1min
Persistent=false

[Install]
WantedBy=timers.target
UNIT
bash -n /usr/local/sbin/grocery-security
systemd-analyze verify /etc/systemd/system/grocery-security.{service,timer}
systemctl daemon-reload
systemctl enable grocery-security.timer
systemctl restart grocery-security.timer
systemctl is-active grocery-security.timer
systemctl list-timers grocery-security.timer --no-pager
