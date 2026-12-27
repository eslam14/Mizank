# Mizanik - Hikvision DVR snapshot + backup helper (runs on the weighbridge PC only)
$ErrorActionPreference = 'Stop'
trap { Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red; Read-Host 'Press Enter to close'; exit 1 }
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$cfgPath = Join-Path $dir 'config.json'
$script:cfg = $null; $script:cred = $null; $script:base = ''; $script:bkDir = ''; $script:bkDir2 = ''; $script:bk2Last = ''; $script:bk2State = 'off'
$script:allowed = @('https://aboessa.cc', 'http://localhost:8787', 'null')
$script:lastFind = [DateTime]::MinValue
function Load-Cfg {
  if (-not (Test-Path $cfgPath)) { $script:cfg = $null; return }
  $c = Get-Content $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
  $script:cred = New-Object System.Net.NetworkCredential($c.username, (ConvertTo-SecureString $c.password_enc))
  $script:allowed = @($c.allowed_origins)
  $script:base = 'http://' + $c.dvr_ip + ':' + $c.dvr_port
  $bk = $c.backup_dir
  if (-not $bk) { $bk = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'MizanikBackup' }
  $script:bkDir = $bk
  $script:bkDir2 = ([string]$c.backup_dir2).Trim()
  if ($script:bkDir2) { $script:bk2State = 'wait' } else { $script:bk2State = 'off' }
  $script:lastFind = [DateTime]::MinValue
  $script:cfg = $c
}
Load-Cfg
$port = 8787
if ($script:cfg -and $script:cfg.helper_port) { $port = [int]$script:cfg.helper_port }
. (Join-Path $dir 'Discover.ps1')
function Resolve-Dvr {
  if (((Get-Date) - $script:lastFind).TotalSeconds -lt 30) { return }
  $script:lastFind = Get-Date
  $ip = Find-Dvr $dir ([int]$cfg.dvr_port) $cred ([string]$cfg.dvr_ip)
  if ($ip) { $script:base = 'http://' + $ip + ':' + $cfg.dvr_port; Write-Host ('DVR found: ' + $ip) }
}
function Safe([string]$s) { return ($s -replace '[^A-Za-z0-9_\-]', '_') }
Add-Type -AssemblyName System.Web.Extensions
$js = New-Object System.Web.Script.Serialization.JavaScriptSerializer
$js.MaxJsonLength = [int]::MaxValue
function Send-Text($rs, [string]$text, [string]$type) {
  $b = [System.Text.Encoding]::UTF8.GetBytes($text)
  $rs.ContentType = $type
  $rs.OutputStream.Write($b, 0, $b.Length); $rs.Close()
}
function Gv($o, [string]$k) { if ($o.ContainsKey($k) -and $null -ne $o[$k]) { return [string]$o[$k] } return '' }
function Save-Setup([string]$body) {
  $o = $js.DeserializeObject($body)
  $old = $script:cfg
  $user = ([string](Gv $o 'username')).Trim()
  if (-not $user) { throw 'DVR username is required' }
  $pw = [string](Gv $o 'password')
  if ($pw) { $enc = ConvertFrom-SecureString (ConvertTo-SecureString $pw -AsPlainText -Force) }
  elseif ($old) { $enc = [string]$old.password_enc }
  else { throw 'DVR password is required' }
  $ip = ([string](Gv $o 'dvr_ip')).Trim()
  if ($ip -and ($ip -notmatch '^[0-9]{1,3}(\.[0-9]{1,3}){3}$')) { throw 'DVR IP is not valid' }
  $dp = ([string](Gv $o 'dvr_port')).Trim(); if (-not $dp) { $dp = '80' }
  $dport = [int]$dp
  $cs = ([string](Gv $o 'cams')).Trim(); if (-not $cs) { $cs = '3' }
  $cnt = [int]$cs
  if ($cnt -lt 1 -or $cnt -gt 16) { throw 'cameras must be 1-16' }
  $bk = ([string](Gv $o 'backup_dir')).Trim()
  if (-not $bk) { $bk = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'MizanikBackup' }
  New-Item -ItemType Directory -Force -Path $bk | Out-Null
  $bk2 = (Gv $o 'backup_dir2').Trim()
  if ($bk2) { try { $r2 = [IO.Path]::GetPathRoot($bk2); if ($r2 -and (Test-Path $r2)) { New-Item -ItemType Directory -Force -Path $bk2 | Out-Null } } catch {} }
  $site = 'https://aboessa.cc'
  $so = ([string](Gv $o 'site')).Trim().TrimEnd('/')
  if ($so -match '^https?://[^/]+$') { $site = $so }
  if ($old -and $old.token) { $token = [string]$old.token } else { $token = -join ((48..57) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ }) }
  $relayEmail = ''; $relayPassEnc = ''
  if ($old) { $relayEmail = [string]$old.relay_email; $relayPassEnc = [string]$old.relay_pass_enc }
  $rphone = (([string](Gv $o 'relay_phone')) -replace '\D', '')
  $rpass = [string](Gv $o 'relay_pass')
  if ($rphone -and $rpass) {
    $relayEmail = $rphone + '@mizanik.app'
    $relayPassEnc = ConvertFrom-SecureString (ConvertTo-SecureString $rpass -AsPlainText -Force)
  }
  $ch = [ordered]@{}
  for ($i = 1; $i -le $cnt; $i++) { $ch["$i"] = "/ISAPI/Streaming/channels/$($i)01/picture" }
  $nc = [ordered]@{
    dvr_ip = $ip; dvr_port = $dport; username = $user
    password_enc = $enc
    helper_port = 8787; token = $token; backup_dir = $bk; backup_dir2 = $bk2
    allowed_origins = @($site, 'null', 'http://localhost:8787')
    channels = $ch
    relay_url = 'https://jjzksszpkqfdbuuymszy.supabase.co'
    relay_key = 'sb_publishable_ZlaiRsvqPciZHOc0B2a-vw__OEEkSZn'
    relay_email = $relayEmail
    relay_pass_enc = $relayPassEnc
  }
  $nc | ConvertTo-Json -Depth 5 | Set-Content $cfgPath -Encoding UTF8
  [IO.File]::WriteAllText((Join-Path $dir 'link.txt'), ($site + '/#hl=' + $token + '.' + $cnt), (New-Object System.Text.UTF8Encoding($false)))
  $parent = Split-Path -Parent $dir
  if (Test-Path (Join-Path $parent 'mizanik.html')) {
    $hj = "window.MZ_HELPER={base:'http://localhost:8787',token:'$token',cams:$cnt};"
    [IO.File]::WriteAllText((Join-Path $parent 'helper-config.js'), $hj, (New-Object System.Text.UTF8Encoding($false)))
  }
  Load-Cfg
  if ($relayEmail -and $relayPassEnc) {
    $rl = Join-Path $dir 'Relay.ps1'
    Start-Process powershell -WindowStyle Hidden -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-Command', ('Start-Sleep -Seconds 4; & ''' + $rl + ''''))
  }
  return ('{"ok":true,"token":"' + $token + '","cams":' + $cnt + '}')
}
function Save-Backup([string]$body, [string]$bkDir) {
  $o = $js.DeserializeObject($body)
  $now = Get-Date
  $day = $now.ToString('yyyy-MM-dd'); $tm = $now.ToString('HHmmss')
  $t = Safe ([string]$o['table']); $id = Safe ([string]$o['id'])
  $tdir = Join-Path (Join-Path $bkDir $day) $t
  New-Item -ItemType Directory -Force -Path $tdir | Out-Null
  if ($o['rec']) {
    $json = $js.Serialize($o['rec'])
    [IO.File]::WriteAllText((Join-Path $tdir ($id + '__' + $tm + '.json')), $json, (New-Object System.Text.UTF8Encoding($true)))
  }
  if ($o['photos'] -and $o['photos'].Count -gt 0) {
    $pdir = Join-Path (Join-Path $bkDir $day) 'photos'
    New-Item -ItemType Directory -Force -Path $pdir | Out-Null
    $i = 0
    foreach ($ph in $o['photos']) {
      $i++
      $bytes = [Convert]::FromBase64String([string]$ph['b64'])
      $fn = (Safe ([string]$o['ticket'])) + '_' + (Safe ([string]$ph['step'])) + '_' + $i + '_' + $tm + '.jpg'
      [IO.File]::WriteAllBytes((Join-Path $pdir $fn), $bytes)
    }
  }
  $line = $now.ToString('s') + "`t" + $o['action'] + "`t" + $o['table'] + "`t" + $o['id'] + "`t" + $o['user']
  Add-Content -Path (Join-Path $bkDir 'changes.log') -Value $line -Encoding UTF8
}

function Get-Snapshot([string]$path) {
  try { return ,(Get-Snapshot1 $path) } catch { Resolve-Dvr; return ,(Get-Snapshot1 $path) }
}
function Get-Snapshot1([string]$path) {
  $uri = New-Object System.Uri($script:base + $path)
  $cc = New-Object System.Net.CredentialCache
  $cc.Add($uri, 'Digest', $cred)
  $cc.Add($uri, 'Basic', $cred)
  $req = [System.Net.HttpWebRequest]::Create($uri)
  $req.Credentials = $cc
  $req.Timeout = 4000
  $req.ReadWriteTimeout = 4000
  $resp = $req.GetResponse()
  try {
    $ms = New-Object System.IO.MemoryStream
    $resp.GetResponseStream().CopyTo($ms)
    return ,$ms.ToArray()
  } finally { $resp.Close() }
}

$listener = New-Object System.Net.HttpListener
$listener.Prefixes.Add("http://localhost:$port/")
try { $listener.Prefixes.Add("http://127.0.0.1:$port/") } catch {}
try { $listener.Start() } catch { Write-Host 'Helper already running (port in use).'; exit 0 }
if ($script:cfg -and -not $script:cfg.dvr_ip) { Resolve-Dvr }
Write-Host "Mizanik camera helper running on http://localhost:$port  (close this window to stop)"

while ($listener.IsListening) {
  $ctx = $listener.GetContext()
  $rq = $ctx.Request; $rs = $ctx.Response
  try {
    $origin = $rq.Headers['Origin']
    $okOrigin = (-not $origin) -or ($allowed -contains $origin)
    if ($origin -and $okOrigin) {
      $rs.Headers.Add('Access-Control-Allow-Origin', $origin)
      $rs.Headers.Add('Vary', 'Origin')
      $rs.Headers.Add('Access-Control-Allow-Private-Network', 'true')
      $rs.Headers.Add('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
      $rs.Headers.Add('Access-Control-Allow-Headers', '*')
    }
    if ($rq.HttpMethod -eq 'OPTIONS') { $rs.StatusCode = 204; $rs.Close(); continue }
    if (-not $okOrigin) { $rs.StatusCode = 403; $rs.Close(); continue }
    $p = $rq.Url.AbsolutePath
    $q = $rq.QueryString['k']
    $isCfg = [bool]$script:cfg
    $tokOk = $isCfg -and ($q -eq [string]$script:cfg.token)
    if ($p -eq '/setup/status') {
      $st = @{ configured = $isCfg }
      if ($tokOk) {
        $c = $script:cfg
        $st['dvr_ip'] = [string]$c.dvr_ip; $st['dvr_port'] = [string]$c.dvr_port; $st['username'] = [string]$c.username
        $st['cams'] = @($c.channels.PSObject.Properties).Count; $st['backup_dir'] = [string]$c.backup_dir
        $st['backup_dir2'] = [string]$c.backup_dir2; $st['bk2_state'] = $script:bk2State; $st['bk2_last'] = $script:bk2Last
        $st['relay'] = [bool]($c.relay_email -and $c.relay_pass_enc)
        $st['relay_phone'] = ([string]$c.relay_email) -replace '@mizanik.app$', ''
      }
      Send-Text $rs ($js.Serialize($st)) 'application/json; charset=utf-8'; continue
    }
    if ($rq.HttpMethod -eq 'POST' -and $p -eq '/setup') {
      if ($isCfg -and -not $tokOk) { $rs.StatusCode = 401; $rs.Close(); continue }
      $sr = New-Object System.IO.StreamReader($rq.InputStream, [System.Text.Encoding]::UTF8)
      $body = $sr.ReadToEnd(); $sr.Close()
      try { $res = Save-Setup $body; Send-Text $rs $res 'application/json; charset=utf-8' }
      catch { $rs.StatusCode = 400; Send-Text $rs ('{"ok":false,"error":"' + (($_.Exception.Message) -replace '[\\"\r\n]', ' ') + '"}') 'application/json; charset=utf-8' }
      continue
    }
    if (-not $isCfg) { $rs.StatusCode = 503; $rs.Close(); continue }
    if (-not $tokOk) { $rs.StatusCode = 401; $rs.Close(); continue }
    if ($p -eq '/health') {
      $b = [System.Text.Encoding]::UTF8.GetBytes('ok')
      $rs.ContentType = 'text/plain'; $rs.OutputStream.Write($b, 0, $b.Length); $rs.Close(); continue
    }
    if ($p -eq '/discover') {
      $script:lastFind = [DateTime]::MinValue
      $cacheF = Join-Path $dir 'dvr_ip.txt'
      if (Test-Path $cacheF) { Remove-Item $cacheF -Force }
      Resolve-Dvr
      $ipf = ([string]$script:base) -replace '^http://', '' -replace ':\d+$', ''
      if ((Test-Dvr $ipf ([int]$cfg.dvr_port) $cred)) { $msg = 'ok:' + $ipf } else { $msg = 'none' }
      $b = [System.Text.Encoding]::UTF8.GetBytes($msg)
      $rs.ContentType = 'text/plain'; $rs.OutputStream.Write($b, 0, $b.Length); $rs.Close(); continue
    }
    if ($rq.HttpMethod -eq 'POST' -and ($p -eq '/backup' -or $p -eq '/backup/full')) {
      $sr = New-Object System.IO.StreamReader($rq.InputStream, [System.Text.Encoding]::UTF8)
      $body = $sr.ReadToEnd(); $sr.Close()
      New-Item -ItemType Directory -Force -Path $bkDir | Out-Null
      if ($p -eq '/backup/full') {
        [IO.File]::WriteAllText((Join-Path $bkDir ('full_' + (Get-Date).ToString('yyyyMMdd_HHmmss') + '.json')), $body, (New-Object System.Text.UTF8Encoding($true)))
      } else { Save-Backup $body $bkDir }
      if ($script:bkDir2) {
        try {
          $root2 = [IO.Path]::GetPathRoot($script:bkDir2)
          if ($root2 -and (Test-Path $root2)) {
            New-Item -ItemType Directory -Force -Path $script:bkDir2 | Out-Null
            if ($p -eq '/backup/full') {
              [IO.File]::WriteAllText((Join-Path $script:bkDir2 ('full_' + (Get-Date).ToString('yyyyMMdd_HHmmss') + '.json')), $body, (New-Object System.Text.UTF8Encoding($true)))
            } else { Save-Backup $body $script:bkDir2 }
            $script:bk2Last = (Get-Date).ToString('s'); $script:bk2State = 'ok'
          } else { $script:bk2State = 'missing' }
        } catch { $script:bk2State = 'missing' }
      }
      $b = [System.Text.Encoding]::UTF8.GetBytes('ok')
      $rs.ContentType = 'text/plain'; $rs.OutputStream.Write($b, 0, $b.Length); $rs.Close(); continue
    }
    if ($p -match '^/snap/(\d+)$') {
      $n = $Matches[1]
      $chan = $cfg.channels.$n
      if (-not $chan) { $rs.StatusCode = 404; $rs.Close(); continue }
      $bytes = Get-Snapshot $chan
      $rs.ContentType = 'image/jpeg'
      $rs.Headers.Add('Cache-Control', 'no-store')
      $rs.ContentLength64 = $bytes.Length
      $rs.OutputStream.Write($bytes, 0, $bytes.Length)
      $rs.Close(); continue
    }
    $rs.StatusCode = 404; $rs.Close()
  } catch {
    try {
      $rs.StatusCode = 502
      $b = [System.Text.Encoding]::UTF8.GetBytes('camera error: ' + $_.Exception.Message)
      $rs.OutputStream.Write($b, 0, $b.Length); $rs.Close()
    } catch {}
  }
}
