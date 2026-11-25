#!/usr/bin/env bash
# One-time host setup of NASDAQ Scanner V2 on the EXISTING Always Free VM (Ubuntu, E2.1.Micro, 1 GB RAM).
# Run as root by deploy/oci/cloudshell_setup.sh over SSH:
#   sudo bash setup_host.sh <domain> "<deploy-pubkey>" "<verify-pubkey>"
# Idempotent. Everything lives in a separate V2 namespace and never touches the old project's files:
#   users nsv2 (service), nsv2deploy / nsv2verify (forced-command SSH), nsv2caddy (proxy)
#   /opt/nasdaq-scanner-v2, /var/lib/nasdaq-scanner-v2, /etc/nasdaq-scanner-v2, units nsv2-*
# Low-memory profile: 1 GiB swap file (if no swap), uv-managed Python 3.12 (OS-independent),
# static Caddy binary with GOMEMLIMIT. Timers are installed DISABLED.
set -euo pipefail
domain="${1:?domain}"; deploy_pub="${2:?deploy public key}"; verify_pub="${3:?verify public key}"
here="$(cd "$(dirname "$0")" && pwd)"
APP=/opt/nasdaq-scanner-v2; DATA=/var/lib/nasdaq-scanner-v2; ETC=/etc/nasdaq-scanner-v2
MARK="$ETC/.created-by-nasdaq-scanner-v2"
UV_VER=0.13.9; CADDY_VER=2.11.8
log() { echo ">> $*"; }

. /etc/os-release
[[ "$ID" == ubuntu ]] || { echo "only Ubuntu is supported (found $ID)"; exit 2; }
case "$(uname -m)" in
  x86_64)  UVA=x86_64;  UVS=a7fbaff2b9a271d85c1bdb540941090fd1ce011797b4abeb48e4dcd39c2471d5; CA=amd64
           CS=c863699eee84c6b410573de2ec67af81d07eb054f9020bb98f3c6cb256fea4be2fd1acfbd39110c649c3338282593bba3d3ed6424d91b7f5675e8b877a8999e9 ;;
  aarch64) UVA=aarch64; UVS=0797542018e541a9288855df555c8077eed06f7a47d206362030480e8ecc9f3d; CA=arm64
           CS=6a285426268c8f987e0c459f61dc5af3c25e663955c0e4dddc6e187722b7cdd15e4233ff0e570a4ee17b3c68d59e2a61ce96d2f6be55ea58eead6a334859557c ;;
  *) echo "unsupported arch"; exit 2 ;;
esac

# Never take over paths that V2 did not create (protects the old project's data).
for p in "$APP" "$DATA" "$ETC"; do
  if [[ -e "$p" && ! -e "$MARK" ]]; then echo "REFUSING: $p exists but was not created by V2"; exit 3; fi
done

log "packages (minimal)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends curl ca-certificates openssl

log "swap"
swap_mb=$(awk '/SwapTotal/ {print int($2/1024)}' /proc/meminfo)
free_mb=$(df -Pm / | awk 'NR==2 {print $4}')
if (( swap_mb < 900 )); then
  if (( free_mb > 4096 )); then
    if [[ ! -f /swapfile-nsv2 ]]; then
      fallocate -l 1G /swapfile-nsv2 || dd if=/dev/zero of=/swapfile-nsv2 bs=1M count=1024 status=none
      chmod 600 /swapfile-nsv2; mkswap -q /swapfile-nsv2
    fi
    swapon /swapfile-nsv2 2>/dev/null || true
    grep -q '^/swapfile-nsv2 ' /etc/fstab || echo '/swapfile-nsv2 none swap sw 0 0' >> /etc/fstab
  else
    log "WARNING: only ${free_mb} MiB disk free; swap not created"
  fi
fi
echo 'vm.swappiness=10' > /etc/sysctl.d/90-nsv2.conf; sysctl -q -p /etc/sysctl.d/90-nsv2.conf || true

log "users and directories"
id nsv2 >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin nsv2
id nsv2caddy >/dev/null 2>&1 || useradd --system --home /var/lib/nsv2-caddy --shell /usr/sbin/nologin nsv2caddy
for u in nsv2deploy nsv2verify; do
  id "$u" >/dev/null 2>&1 || useradd --create-home --shell /bin/bash "$u"
  usermod -p '*' "$u"   # no password login (key-only), but not "locked" (sshd may refuse locked accounts)
done
install -d -m 0750 -o root -g root "$ETC"; touch "$MARK"
install -d -m 0755 -o root -g root "$APP" "$APP/releases" "$APP/tools"
install -d -m 0750 -o nsv2 -g nsv2 "$DATA" "$DATA/backups"
install -d -m 0700 -o nsv2deploy -g nsv2deploy /var/lib/nsv2-deploy /var/lib/nsv2-deploy/incoming
install -d -m 0750 -o nsv2caddy -g nsv2caddy /var/lib/nsv2-caddy
echo 'd /run/nasdaq-scanner-v2 0750 nsv2 nsv2 -' > /etc/tmpfiles.d/nasdaq-scanner-v2.conf
systemd-tmpfiles --create /etc/tmpfiles.d/nasdaq-scanner-v2.conf
[[ -f "$ETC/scanner.env" ]] || install -m 0600 -o root -g root "$here/../../.env.example" "$ETC/scanner.env"

log "Python 3.12 via uv $UV_VER (independent of the OS Python)"
if [[ ! -x "$APP/tools/python3" ]]; then
  tmp=$(mktemp -d)
  curl -fsSLo "$tmp/uv.tgz" "https://github.com/astral-sh/uv/releases/download/$UV_VER/uv-$UVA-unknown-linux-gnu.tar.gz"
  echo "$UVS  $tmp/uv.tgz" | sha256sum -c - >/dev/null
  tar -xzf "$tmp/uv.tgz" -C "$tmp"
  install -m 0755 "$tmp/uv-$UVA-unknown-linux-gnu/uv" "$APP/tools/uv"
  UV_PYTHON_INSTALL_DIR="$APP/python" "$APP/tools/uv" python install 3.12 --quiet
  py="$(UV_PYTHON_INSTALL_DIR="$APP/python" "$APP/tools/uv" python find 3.12)"
  ln -sfn "$py" "$APP/tools/python3"
  chmod -R a+rX "$APP/python"
  rm -r "$tmp"
fi
"$APP/tools/python3" --version

log "Caddy $CADDY_VER (static binary)"
if [[ ! -x /usr/local/bin/caddy ]] || ! /usr/local/bin/caddy version | grep -q "v$CADDY_VER"; then
  tmp=$(mktemp -d)
  curl -fsSLo "$tmp/caddy.tgz" "https://github.com/caddyserver/caddy/releases/download/v$CADDY_VER/caddy_${CADDY_VER}_linux_$CA.tar.gz"
  echo "$CS  $tmp/caddy.tgz" | sha512sum -c - >/dev/null
  tar -xzf "$tmp/caddy.tgz" -C "$tmp" caddy
  install -m 0755 "$tmp/caddy" /usr/local/bin/caddy
  rm -r "$tmp"
fi
echo "SCANNER_DOMAIN=$domain" > /etc/default/nsv2-caddy
install -d -m 0755 /etc/nsv2-caddy
install -m 0644 "$here/Caddyfile" /etc/nsv2-caddy/Caddyfile

log "TLS certificate reuse (copy only; the old project's files are never modified)"
NEW_CERTS=/var/lib/nsv2-caddy/caddy/certificates
existing="$(find "$NEW_CERTS" -path "*/$domain/$domain.crt" 2>/dev/null || true)"
if [[ -z "$existing" ]]; then
  for old in /var/lib/caddy/.local/share/caddy/certificates /root/.local/share/caddy/certificates \
             /home/*/.local/share/caddy/certificates; do
    crt="$( (find "$old" -path "*/$domain/$domain.crt" 2>/dev/null || true) | head -1)"
    [[ -n "$crt" ]] || continue
    if openssl x509 -in "$crt" -noout -checkend $((14*24*3600)) >/dev/null 2>&1; then
      issuer_dir="$(basename "$(dirname "$(dirname "$crt")")")"
      install -d -o nsv2caddy -g nsv2caddy -m 0700 "$NEW_CERTS/$issuer_dir"
      cp -a "$(dirname "$crt")" "$NEW_CERTS/$issuer_dir/"
      chown -R nsv2caddy:nsv2caddy /var/lib/nsv2-caddy
      log "reused valid Caddy certificate for $domain from $old (Caddy will renew it)"
    else
      log "old Caddy certificate for $domain expires within 14 days; a fresh one will be issued"
    fi
    break
  done
fi
le="/etc/letsencrypt/live/$domain/fullchain.pem"
if [[ -f "$le" ]]; then
  log "old certbot certificate found (left untouched): $(openssl x509 -in "$le" -noout -enddate 2>/dev/null). V2's Caddy issues and renews its own free certificate for $domain."
fi

log "forced-command scripts, sudoers, SSH identities"
install -m 0755 "$here/nsv2-deploy" /usr/local/sbin/nsv2-deploy
install -m 0755 "$here/nsv2-verify" /usr/local/sbin/nsv2-verify
install -m 0750 "$here/nsv2-install" /usr/local/sbin/nsv2-install
install -m 0750 "$here/nsv2-admin"   /usr/local/sbin/nsv2-admin
install -m 0644 "$here/../release/verify_archive.py" "$APP/tools/verify_archive.py"
cat > /etc/sudoers.d/nasdaq-scanner-v2 <<'SUD'
nsv2deploy ALL=(root) NOPASSWD: /usr/local/sbin/nsv2-install deploy *, /usr/local/sbin/nsv2-install rollback *, /usr/local/sbin/nsv2-install status
nsv2verify ALL=(root) NOPASSWD: /usr/local/sbin/nsv2-install status, /usr/local/sbin/nsv2-install check
Defaults:nsv2deploy !requiretty
Defaults:nsv2verify !requiretty
SUD
chmod 0440 /etc/sudoers.d/nasdaq-scanner-v2
visudo -cf /etc/sudoers.d/nasdaq-scanner-v2 >/dev/null
for pair in "nsv2deploy:/usr/local/sbin/nsv2-deploy:$deploy_pub" "nsv2verify:/usr/local/sbin/nsv2-verify:$verify_pub"; do
  u="${pair%%:*}"; rest="${pair#*:}"; cmd="${rest%%:*}"; key="${rest#*:}"
  if [[ "$key" == "-" ]]; then log "keeping existing authorized key for $u"; continue; fi
  install -d -m 0700 -o "$u" -g "$u" "/home/$u/.ssh"
  echo "command=\"$cmd\",restrict $key" > "/home/$u/.ssh/authorized_keys"
  chown "$u:$u" "/home/$u/.ssh/authorized_keys"; chmod 0600 "/home/$u/.ssh/authorized_keys"
done

log "systemd units (timers stay disabled until owner approval)"
install -m 0644 "$here/../systemd/"nsv2-*.service "$here/../systemd/"nsv2-*.timer "$here/../systemd/nsv2.slice" /etc/systemd/system/
systemctl daemon-reload
systemctl enable nsv2-api.service >/dev/null
systemctl enable nsv2-caddy.service >/dev/null; systemctl restart nsv2-caddy.service

log "host firewall 80/443 (Oracle Ubuntu images only allow SSH by default)"
if command -v iptables >/dev/null; then
  for p in 80 443; do
    iptables -C INPUT -p tcp --dport $p -m state --state NEW -j ACCEPT 2>/dev/null \
      || iptables -I INPUT 1 -p tcp --dport $p -m state --state NEW -j ACCEPT
  done
  if command -v netfilter-persistent >/dev/null; then netfilter-persistent save >/dev/null 2>&1 || true; fi
fi
free -m; swapon --show || true
log "host setup complete"
