# Mizanik - cloud relay: gives DVR photos to ANY device at this location (phones too)
# Runs in the background on the location PC. It polls Supabase for photo requests, grabs snapshots from the DVR, uploads them.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$cfgPath = Join-Path $dir 'config.json'
if (-not (Test-Path $cfgPath)) { exit 0 }
$cfg = Get-Content $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
$cfgStamp = (Get-Item $cfgPath).LastWriteTime
if (-not $cfg.relay_url -or -not $cfg.relay_email -or -not $cfg.relay_pass_enc) { exit 0 }
$created = $false
$mutex = New-Object System.Threading.Mutex($true, 'Global\MizanikRelay', [ref]$created)
if (-not $created) { exit 0 }
$logPath = Join-Path $dir 'relay.log'
function Log([string]$m) {
  try {
    if ((Test-Path $logPath) -and ((Get-Item $logPath).Length -gt 200000)) { Remove-Item $logPath -Force }
    Add-Content -Path $logPath -Value ((Get-Date).ToString('s') + '  ' + $m) -Encoding UTF8
  } catch {}
}
$dvrCred = New-Object System.Net.NetworkCredential($cfg.username, (ConvertTo-SecureString $cfg.password_enc))
. (Join-Path $dir 'Discover.ps1')
$script:dvrBase = 'http://' + $cfg.dvr_ip + ':' + $cfg.dvr_port
$script:lastFind = [DateTime]::MinValue
$script:dvrIp = [string]$cfg.dvr_ip
function Resolve-Dvr {
  if (((Get-Date) - $script:lastFind).TotalSeconds -lt 30) { return }
  $script:lastFind = Get-Date
  $ip = Find-Dvr $dir ([int]$cfg.dvr_port) $dvrCred $script:dvrIp
  if ($ip) { $script:dvrIp = $ip; $script:dvrBase = 'http://' + $ip + ':' + $cfg.dvr_port; Log ('DVR found: ' + $ip) } else { Log 'DVR not found on the network' }
}
$url = ([string]$cfg.relay_url).TrimEnd('/')
$key = [string]$cfg.relay_key
$relPass = (New-Object System.Net.NetworkCredential('', (ConvertTo-SecureString $cfg.relay_pass_enc))).Password
$script:tok = $null; $script:rtok = $null; $script:exp = [DateTime]::MinValue; $script:uid = $null; $script:loc = 'main'

function Json-Bytes($o) { return [Text.Encoding]::UTF8.GetBytes(($o | ConvertTo-Json -Depth 6 -Compress)) }
function Auth-Login {
  $body = Json-Bytes @{ email = $cfg.relay_email; password = $relPass }
  $r = Invoke-RestMethod -Method Post -Uri ($url + '/auth/v1/token?grant_type=password') -Headers @{ apikey = $key } -ContentType 'application/json' -Body $body -TimeoutSec 20
  Set-Token $r
}
function Set-Token($r) {
  $script:tok = $r.access_token; $script:rtok = $r.refresh_token
  $script:exp = (Get-Date).AddSeconds([int]$r.expires_in - 120)
  if ($r.user) { $script:uid = $r.user.id }
}
function Ensure-Token {
  if ($script:tok -and (Get-Date) -lt $script:exp) { return }
  if ($script:rtok) {
    try {
      $body = Json-Bytes @{ refresh_token = $script:rtok }
      $r = Invoke-RestMethod -Method Post -Uri ($url + '/auth/v1/token?grant_type=refresh_token') -Headers @{ apikey = $key } -ContentType 'application/json' -Body $body -TimeoutSec 20
      Set-Token $r; return
    } catch { Log ('refresh failed: ' + $_.Exception.Message) }
  }
  Auth-Login
}
function H { return @{ apikey = $key; Authorization = ('Bearer ' + $script:tok) } }
function Get-Snapshot([string]$path) {
  try { return ,(Get-Snapshot1 $path) } catch { Resolve-Dvr; return ,(Get-Snapshot1 $path) }
}
function Get-Snapshot1([string]$path) {
  $uri = New-Object System.Uri($script:dvrBase + $path)
  $cc = New-Object System.Net.CredentialCache
  $cc.Add($uri, 'Digest', $dvrCred)
  $cc.Add($uri, 'Basic', $dvrCred)
  $req = [System.Net.HttpWebRequest]::Create($uri)
  $req.Credentials = $cc; $req.Timeout = 5000; $req.ReadWriteTimeout = 5000
  $resp = $req.GetResponse()
  try { $ms = New-Object System.IO.MemoryStream; $resp.GetResponseStream().CopyTo($ms); return ,$ms.ToArray() } finally { $resp.Close() }
}
$channels = @{}
$cfg.channels.PSObject.Properties | ForEach-Object { $channels[$_.Name] = $_.Value }
$camCount = $channels.Count

function Process-Request($rq) {
  $frames = @(); $errs = @()
  $day = (Get-Date).ToString('yyyy-MM-dd')
  foreach ($n in ($channels.Keys | Sort-Object { [int]$_ })) {
    try {
      $bytes = Get-Snapshot $channels[$n]
      $path = 'dvr/' + $day + '/' + $rq.id + '_cam' + $n + '.jpg'
      $h = H; $h['x-upsert'] = 'true'
      Invoke-RestMethod -Method Post -Uri ($url + '/storage/v1/object/weigh-photos/' + $path) -Headers $h -ContentType 'image/jpeg' -Body $bytes -TimeoutSec 30 | Out-Null
      $frames += $path
    } catch { $errs += ('cam' + $n + ': ' + $_.Exception.Message) }
  }
  if ($frames.Count -gt 0) { $upd = @{ status = 'done'; frames = @($frames); done_at = (Get-Date).ToUniversalTime().ToString('o') } }
  else { $upd = @{ status = 'error'; error = (($errs -join ' | ')); done_at = (Get-Date).ToUniversalTime().ToString('o') } }
  $h = H; $h['Prefer'] = 'return=minimal'
  Invoke-RestMethod -Method Patch -Uri ($url + '/rest/v1/cam_requests?id=eq.' + $rq.id) -Headers $h -ContentType 'application/json' -Body (Json-Bytes $upd) -TimeoutSec 20 | Out-Null
  Log ('request ' + $rq.id + ' step=' + $rq.step + ' frames=' + $frames.Count + $(if ($errs.Count) { ' errors=' + ($errs -join ' | ') } else { '' }))
}

Log 'relay starting'
if (-not $script:dvrIp) { Resolve-Dvr }
$lastBeat = [DateTime]::MinValue
$fail = 0
while ($true) {
  try {
    if ((Get-Item $cfgPath).LastWriteTime -ne $cfgStamp) { Log 'config changed - relay restarting'; exit 0 }
    Ensure-Token
    if (-not $script:uid) { Auth-Login }
    if ($script:loc -eq 'main' -and $script:uid) {
      $p = Invoke-RestMethod -Method Get -Uri ($url + '/rest/v1/profiles?id=eq.' + $script:uid + '&select=location_id') -Headers (H) -TimeoutSec 20
      if ($p -and $p[0] -and $p[0].location_id) { $script:loc = [string]$p[0].location_id }
      Log ('location=' + $script:loc)
    }
    if (((Get-Date) - $lastBeat).TotalSeconds -ge 10) {
      $h = H; $h['Prefer'] = 'resolution=merge-duplicates,return=minimal'
      $beat = @{ location_id = $script:loc; last_seen = (Get-Date).ToUniversalTime().ToString('o'); cams = $camCount; info = $script:dvrIp }
      Invoke-RestMethod -Method Post -Uri ($url + '/rest/v1/cam_relay') -Headers $h -ContentType 'application/json' -Body (Json-Bytes $beat) -TimeoutSec 20 | Out-Null
      $lastBeat = Get-Date
    }
    $q = $url + '/rest/v1/cam_requests?status=eq.pending&location_id=eq.' + [Uri]::EscapeDataString($script:loc) + '&order=created_at.asc&limit=5&select=id,step,created_at'
    $list = Invoke-RestMethod -Method Get -Uri $q -Headers (H) -TimeoutSec 20
    foreach ($rq in @($list)) { if ($rq -and $rq.id) { Process-Request $rq } }
    $fail = 0
  } catch {
    $fail++
    Log ('error: ' + $_.Exception.Message)
    $script:tok = $null
    Start-Sleep -Seconds ([Math]::Min(30, 2 * $fail))
  }
  Start-Sleep -Milliseconds 1200
}
