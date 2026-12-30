#!/usr/bin/env bash
# Mizanik photo storage on this server. Usage: bash mz-photos.sh install | status | rollback
set -euo pipefail
MZ=/opt/mizank
D=docker; $D ps >/dev/null 2>&1 || D="sudo docker"
S=""; [ -w "$MZ" ] || S=sudo
DOMAIN=$(tr -d ' \r\n' < "$MZ/domain")
SB_URL="https://jjzksszpkqfdbuuymszy.supabase.co"
SB_KEY="sb_publishable_ZlaiRsvqPciZHOc0B2a-vw__OEEkSZn"
KEEP_DAYS="${KEEP_DAYS:-90}"

case "${1:-}" in
install)
  [ -s "$MZ/Caddyfile" ] && [ -s "$MZ/docker-compose.yml" ] || { echo "Mizanik Caddy is not set up in $MZ"; exit 1; }
  echo "> Backing up current config..."
  $S cp -a "$MZ/Caddyfile" "$MZ/Caddyfile.bak-photos"
  $S cp -a "$MZ/docker-compose.yml" "$MZ/docker-compose.yml.bak-photos"
  $S mkdir -p "$MZ/photos"

  $S tee "$MZ/photos/package.json" >/dev/null <<'PJ'
{"name":"mizank-photos","version":"1.0.0","private":true,"main":"server.js","dependencies":{"sharp":"^0.33.5"}}
PJ

  $S tee "$MZ/photos/Dockerfile" >/dev/null <<'DF'
FROM node:20-alpine
WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev
COPY server.js ./
ENV NODE_ENV=production
EXPOSE 8080
CMD ["node","server.js"]
DF

  $S tee "$MZ/photos/server.js" >/dev/null <<'JS'
'use strict';
const http = require('http'), fs = require('fs'), path = require('path'), crypto = require('crypto');
const sharp = require('sharp');
const DATA = '/data', PORT = 8080;
const DAYS = +process.env.KEEP_DAYS || 90, MAXW = +process.env.MAX_W || 1280, Q = +process.env.JPEG_Q || 72;
const SB = (process.env.SB_URL || '').replace(/\/+$/, ''), KEY = process.env.SB_KEY || '';
const MAXBODY = 20 * 1024 * 1024;
const okTok = new Map();
const reDay = /^\d{4}-\d{2}-\d{2}$/, reName = /^[a-f0-9]{24}\.jpg$/;

async function authed(req) {
  const t = (req.headers.authorization || '').replace(/^Bearer\s+/i, '');
  if (!t) return false;
  const c = okTok.get(t);
  if (c && c > Date.now()) return true;
  try {
    const r = await fetch(SB + '/auth/v1/user', { headers: { apikey: KEY, Authorization: 'Bearer ' + t } });
    if (r.ok) { if (okTok.size > 500) okTok.clear(); okTok.set(t, Date.now() + 60000); return true; }
  } catch (e) {}
  return false;
}
function cors(res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Headers', 'Authorization, Content-Type');
  res.setHeader('Access-Control-Allow-Methods', 'GET, PUT, POST, OPTIONS');
  res.setHeader('Access-Control-Max-Age', '86400');
}
function send(res, code, obj) {
  cors(res); res.statusCode = code;
  res.setHeader('Content-Type', 'application/json');
  res.end(JSON.stringify(obj));
}
function body(req) {
  return new Promise((ok, no) => {
    const a = []; let n = 0;
    req.on('data', c => { n += c.length; if (n > MAXBODY) { no(new Error('too big')); req.destroy(); } else a.push(c); });
    req.on('end', () => ok(Buffer.concat(a)));
    req.on('error', no);
  });
}
function today() { return new Date(Date.now() + 2 * 3600e3).toISOString().slice(0, 10); }
function cleanup() {
  try {
    const cut = new Date(Date.now() - DAYS * 86400e3).toISOString().slice(0, 10);
    for (const d of fs.readdirSync(DATA)) {
      if (reDay.test(d) && d < cut) { fs.rmSync(path.join(DATA, d), { recursive: true, force: true }); console.log('removed day', d); }
    }
  } catch (e) { console.log('cleanup error', e.message); }
}
function stats() {
  let files = 0, bytes = 0;
  try {
    for (const d of fs.readdirSync(DATA)) {
      if (!reDay.test(d)) continue;
      for (const f of fs.readdirSync(path.join(DATA, d))) { files++; bytes += fs.statSync(path.join(DATA, d, f)).size; }
    }
  } catch (e) {}
  return { files, bytes, keep_days: DAYS };
}

http.createServer(async (req, res) => {
  try {
    const u = new URL(req.url, 'http://x'), p = u.pathname;
    if (req.method === 'OPTIONS') { cors(res); res.statusCode = 204; return res.end(); }
    if (p === '/health') return send(res, 200, { ok: true });
    if (req.method === 'GET' && p.startsWith('/f/')) {
      const m = p.split('/');
      if (m.length !== 4 || !reDay.test(m[2]) || !reName.test(m[3])) return send(res, 404, { error: 'not found' });
      const fp = path.join(DATA, m[2], m[3]);
      if (!fs.existsSync(fp)) return send(res, 404, { error: 'gone' });
      cors(res);
      res.setHeader('Content-Type', 'image/jpeg');
      res.setHeader('Cache-Control', 'public, max-age=2592000, immutable');
      return fs.createReadStream(fp).pipe(res);
    }
    if (!(await authed(req))) return send(res, 401, { error: 'unauthorized' });
    if (req.method === 'GET' && p === '/stats') return send(res, 200, stats());
    if (req.method === 'PUT' && p === '/up') {
      let d = u.searchParams.get('d') || today();
      if (!reDay.test(d)) d = today();
      const raw = await body(req);
      if (!raw.length) return send(res, 400, { error: 'empty' });
      const out = await sharp(raw).rotate().resize({ width: MAXW, height: MAXW, fit: 'inside', withoutEnlargement: true }).jpeg({ quality: Q, mozjpeg: true }).toBuffer();
      const name = crypto.randomBytes(12).toString('hex') + '.jpg';
      fs.mkdirSync(path.join(DATA, d), { recursive: true });
      fs.writeFileSync(path.join(DATA, d, name), out);
      return send(res, 200, { ref: 'vps:' + d + '/' + name, bytes: out.length });
    }
    if (req.method === 'POST' && p === '/del') {
      const j = JSON.parse((await body(req)).toString() || '{}');
      let n = 0;
      for (const r of (j.refs || [])) {
        const m = /^vps:(\d{4}-\d{2}-\d{2})\/([a-f0-9]{24}\.jpg)$/.exec(String(r));
        if (m) { try { fs.unlinkSync(path.join(DATA, m[1], m[2])); n++; } catch (e) {} }
      }
      return send(res, 200, { deleted: n });
    }
    return send(res, 404, { error: 'not found' });
  } catch (e) {
    console.log('error', e.message);
    try { send(res, 500, { error: 'server error' }); } catch (x) {}
  }
}).listen(PORT, () => console.log('photos up, keep', DAYS, 'days'));
cleanup(); setInterval(cleanup, 6 * 3600e3);
JS

  $S tee "$MZ/photos.env" >/dev/null <<EOF
SB_URL=$SB_URL
SB_KEY=$SB_KEY
KEEP_DAYS=$KEEP_DAYS
MAX_W=1280
JPEG_Q=72
EOF

  $S tee "$MZ/Caddyfile" >/dev/null <<'CF'
{$MIZANK_DOMAIN} {
	encode zstd gzip
	handle /photos/* {
		uri strip_prefix /photos
		reverse_proxy photos:8080
	}
	handle {
		root * /srv/mizank
		@nocache path /index.html /sw.js /version.json
		header @nocache Cache-Control "no-cache"
		file_server
	}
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
  photos:
    build: ./photos
    container_name: mizank-photos
    restart: unless-stopped
    env_file: photos.env
    volumes:
      - mizank_photos:/data
volumes:
  mizank_caddy_data:
    name: mizank_caddy_data
  mizank_caddy_config:
    name: mizank_caddy_config
  mizank_photos:
    name: mizank_photos
YML

  echo "> Validating Caddy config..."
  $D run --rm -e MIZANK_DOMAIN="$DOMAIN" -v "$MZ/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2 caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1 || {
    echo "Config invalid. Restoring."; $S cp -a "$MZ/Caddyfile.bak-photos" "$MZ/Caddyfile"; $S cp -a "$MZ/docker-compose.yml.bak-photos" "$MZ/docker-compose.yml"; exit 1; }
  echo "> Building photo service (1-2 minutes)..."
  (cd "$MZ" && $D compose build photos 2>&1 | tail -3) || { echo "Build failed."; $S cp -a "$MZ/Caddyfile.bak-photos" "$MZ/Caddyfile"; $S cp -a "$MZ/docker-compose.yml.bak-photos" "$MZ/docker-compose.yml"; exit 1; }
  (cd "$MZ" && $D compose up -d 2>&1 | tail -4)
  echo "> Reloading Caddy..."
  $D exec mizank-caddy caddy reload --config /etc/caddy/Caddyfile --force >/dev/null 2>&1 || $D restart mizank-caddy >/dev/null
  ok=0
  for i in $(seq 1 20); do
    code=$(curl -sS -o /dev/null -w '%{http_code}' --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/photos/health" 2>/dev/null || true)
    [ "$code" = "200" ] && { ok=1; break; }
    sleep 2
  done
  site=$(curl -sS -o /dev/null -w '%{http_code}' --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/version.json" 2>/dev/null || true)
  if [ "$ok" = 1 ] && [ "$site" = "200" ]; then
    echo "OK photo service is running at https://$DOMAIN/photos (keeps $KEEP_DAYS days). Site still OK."
  else
    echo "FAILED (health=$code site=$site). Restoring previous config..."
    $S cp -a "$MZ/Caddyfile.bak-photos" "$MZ/Caddyfile"; $S cp -a "$MZ/docker-compose.yml.bak-photos" "$MZ/docker-compose.yml"
    (cd "$MZ" && $D compose up -d --remove-orphans 2>&1 | tail -3) || true
    $D exec mizank-caddy caddy reload --config /etc/caddy/Caddyfile --force >/dev/null 2>&1 || $D restart mizank-caddy >/dev/null 2>&1 || true
    exit 1
  fi
  ;;
status)
  $D ps --filter name=mizank --format '{{.Names}} | {{.Status}}'
  curl -sS --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/photos/health" || true; echo
  $D system df -v 2>/dev/null | grep -E "mizank_photos" || true
  df -h / | tail -1
  ;;
*) echo "Use: install | status"; exit 1;;
esac
