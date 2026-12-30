#!/usr/bin/env bash
# Independent Caddy for Mizanik. Usage: bash mz-caddy.sh prepare | cutover | rollback
set -euo pipefail
MZ=/opt/mizank
D=docker; $D ps >/dev/null 2>&1 || D="sudo docker"
S=""; [ -w "$MZ" ] || S=sudo
DOMAIN=$(tr -d ' \r\n' < "$MZ/domain")
[ -n "$DOMAIN" ] || { echo "No domain in $MZ/domain"; exit 1; }

case "${1:-}" in
check)
  echo "== whoami: $(id -un) host: $(hostname)"
  echo "== disk"; df -h / | tail -1
  echo "== domain file: $(cat "$MZ/domain" 2>/dev/null || echo none)"
  echo "== /opt/mizank"; ls -la "$MZ" 2>&1 | head -20
  echo "== site version: $(cat "$MZ/site/version.json" 2>/dev/null || echo none)"
  echo "== containers"; $D ps --format '{{.Names}} | {{.Image}} | {{.Ports}}' 2>&1 | head -20
  echo "== volumes"; $D volume ls --format '{{.Name}}' 2>&1 | head -30
  echo "== compose"; $D compose version 2>&1 | head -1
  ;;
prepare)
  [ -s "$MZ/site/index.html" ] || { echo "Missing $MZ/site/index.html"; exit 1; }
  echo "MIZANK_DOMAIN=$DOMAIN" | $S tee "$MZ/.env" >/dev/null
  $S tee "$MZ/Caddyfile" >/dev/null <<'CF'
{$MIZANK_DOMAIN} {
	root * /srv/mizank
	encode zstd gzip
	@nocache path /index.html /sw.js /version.json
	header @nocache Cache-Control "no-cache"
	file_server
}
www.{$MIZANK_DOMAIN} {
	redir https://{$MIZANK_DOMAIN}{uri} permanent
}
CF
  $S tee "$MZ/docker-compose.yml" >/dev/null <<'YML'
name: mizank
services:
  caddy:
    image: caddy:2
    container_name: mizank-caddy
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
      - "443:443/udp"
    env_file: .env
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - /opt/mizank/site:/srv/mizank:ro
      - mizank_caddy_data:/data
      - mizank_caddy_config:/config
volumes:
  mizank_caddy_data:
    name: mizank_caddy_data
  mizank_caddy_config:
    name: mizank_caddy_config
YML
  $D volume create mizank_caddy_data >/dev/null
  $D volume create mizank_caddy_config >/dev/null
  if $D volume inspect wesla_caddy_data >/dev/null 2>&1; then
    echo "> Copying certificates (read-only from wesla_caddy_data)..."
    $D run --rm -v wesla_caddy_data:/from:ro -v mizank_caddy_data:/to caddy:2 sh -c 'cp -a /from/. /to/'
  else
    echo "! No wesla_caddy_data volume: a new certificate will be requested"
  fi
  echo "> Validating config..."
  $D run --rm -e MIZANK_DOMAIN="$DOMAIN" -v "$MZ/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2 caddy validate --config /etc/caddy/Caddyfile
  OLD=$($D ps --filter publish=443 --format '{{.Names}}' | head -1)
  echo "$OLD" | $S tee "$MZ/.old_caddy" >/dev/null
  echo "OK ready. Container now on 443: ${OLD:-none}"
  echo "Next step: bash $0 cutover"
  ;;
cutover)
  OLD=$(cat "$MZ/.old_caddy" 2>/dev/null || true)
  [ -n "$OLD" ] || { echo "Run prepare first (or there is no old container)"; exit 1; }
  echo "> Stopping $OLD (no volume is removed)..."
  $D stop "$OLD" >/dev/null
  (cd "$MZ" && $D compose up -d)
  ok=0
  for i in $(seq 1 25); do
    code=$(curl -sS -o /dev/null -w '%{http_code}' --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/version.json" 2>/dev/null || true)
    [ "$code" = "200" ] && { ok=1; break; }
    sleep 2
  done
  if [ "$ok" = 1 ]; then
    $D update --restart=no "$OLD" >/dev/null
    echo "OK https://$DOMAIN works with a valid certificate from the Mizanik Caddy. Old container ($OLD) is stopped and will not auto-start."
  else
    echo "FAILED. Restoring the old container..."
    (cd "$MZ" && $D compose down) || true
    $D start "$OLD" >/dev/null
    echo "$OLD restored. Send me the messages above."
    exit 1
  fi
  ;;
rollback)
  OLD=$(cat "$MZ/.old_caddy")
  (cd "$MZ" && $D compose down) || true
  $D update --restart=unless-stopped "$OLD" >/dev/null
  $D start "$OLD" >/dev/null
  echo "OK restored $OLD"
  ;;
*) echo "Use: check | prepare | cutover | rollback"; exit 1;;
esac
