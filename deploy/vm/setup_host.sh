#!/usr/bin/env bash
# One-time host bootstrap for an Oracle Always Free Ubuntu VM (24.04 recommended), run as root
# from OCI Cloud Shell over SSH:  sudo bash setup_host.sh <domain> "<deployer-pubkey>" "<verifier-pubkey>"
# Idempotent. Creates: service user 'scanner', forced-command users 'deployer' and 'verifier',
# directories, sudoers (deployer/verifier -> scanner-install only), systemd units (timers left DISABLED),
# Caddy HTTPS reverse proxy, host firewall for 80/443. Secrets are NOT handled here.
set -euo pipefail
domain="${1:?domain (e.g. 1-2-3-4.sslip.io)}"
deploy_pub="${2:?deployer public key}"
verify_pub="${3:?verifier public key}"
here="$(cd "$(dirname "$0")" && pwd)"

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3 python3-venv sqlite3 curl caddy unattended-upgrades

id scanner  >/dev/null 2>&1 || useradd --system --home /var/lib/nasdaq-scanner --shell /usr/sbin/nologin scanner
for u in deployer verifier; do
  id "$u" >/dev/null 2>&1 || useradd --create-home --shell /bin/bash "$u"
  passwd -l "$u" >/dev/null
done

install -d -m 0755 -o root -g root /opt/nasdaq-scanner /opt/nasdaq-scanner/releases /opt/nasdaq-scanner/tools
install -d -m 0750 -o scanner -g scanner /var/lib/nasdaq-scanner /var/lib/nasdaq-scanner/backups
install -d -m 0700 -o deployer -g deployer /var/lib/nasdaq-scanner-deploy /var/lib/nasdaq-scanner-deploy/incoming
install -d -m 0750 -o root -g root /etc/nasdaq-scanner
if [[ ! -f /etc/nasdaq-scanner/scanner.env ]]; then
  install -m 0600 -o root -g root "$here/../../.env.example" /etc/nasdaq-scanner/scanner.env
  echo ">> Edit /etc/nasdaq-scanner/scanner.env directly on the VM to add secrets (never via chat/GitHub)."
fi

install -m 0755 "$here/scanner-deploy"  /usr/local/sbin/scanner-deploy
install -m 0755 "$here/scanner-verify"  /usr/local/sbin/scanner-verify
install -m 0750 "$here/scanner-install" /usr/local/sbin/scanner-install
install -m 0750 "$here/scanner-admin"   /usr/local/sbin/scanner-admin
echo 'd /run/nasdaq-scanner 0750 scanner scanner -' > /etc/tmpfiles.d/nasdaq-scanner.conf
systemd-tmpfiles --create /etc/tmpfiles.d/nasdaq-scanner.conf
install -m 0644 "$here/../release/verify_archive.py" /opt/nasdaq-scanner/tools/verify_archive.py

cat > /etc/sudoers.d/nasdaq-scanner <<'SUD'
deployer ALL=(root) NOPASSWD: /usr/local/sbin/scanner-install deploy *, /usr/local/sbin/scanner-install rollback *, /usr/local/sbin/scanner-install status
verifier ALL=(root) NOPASSWD: /usr/local/sbin/scanner-install status, /usr/local/sbin/scanner-install check
Defaults:deployer !requiretty
Defaults:verifier !requiretty
SUD
chmod 0440 /etc/sudoers.d/nasdaq-scanner
visudo -cf /etc/sudoers.d/nasdaq-scanner

opts='restrict'
for pair in "deployer:/usr/local/sbin/scanner-deploy:$deploy_pub" "verifier:/usr/local/sbin/scanner-verify:$verify_pub"; do
  u="${pair%%:*}"; rest="${pair#*:}"; cmd="${rest%%:*}"; key="${rest#*:}"
  install -d -m 0700 -o "$u" -g "$u" "/home/$u/.ssh"
  echo "command=\"$cmd\",$opts $key" > "/home/$u/.ssh/authorized_keys"
  chown "$u:$u" "/home/$u/.ssh/authorized_keys"; chmod 0600 "/home/$u/.ssh/authorized_keys"
done

install -m 0644 "$here/../systemd/"*.service "$here/../systemd/"*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable scanner-api.service
# Timers are installed but NOT enabled; activation is a separate owner-approved step (RUNBOOK §Activation).

echo "SCANNER_DOMAIN=$domain" > /etc/default/caddy-scanner
install -m 0644 "$here/Caddyfile" /etc/caddy/Caddyfile
mkdir -p /etc/systemd/system/caddy.service.d
printf '[Service]\nEnvironmentFile=/etc/default/caddy-scanner\n' > /etc/systemd/system/caddy.service.d/env.conf
systemctl daemon-reload
systemctl restart caddy

# Oracle Ubuntu images ship iptables rules that only allow SSH; open 80/443 (persisted).
if command -v iptables >/dev/null; then
  for p in 80 443; do
    iptables -C INPUT -p tcp --dport $p -m state --state NEW -j ACCEPT 2>/dev/null \
      || iptables -I INPUT 1 -p tcp --dport $p -m state --state NEW -j ACCEPT
  done
  command -v netfilter-persistent >/dev/null && netfilter-persistent save || true
fi
echo "Host setup complete. Next: add secrets to /etc/nasdaq-scanner/scanner.env, then run the GitHub 'Deploy' workflow."
