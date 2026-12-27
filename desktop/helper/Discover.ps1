# Mizanik - finds the Hikvision DVR on the local network by itself
function Test-Dvr([string]$ip, [int]$port, $cred) {
  try {
    $uri = New-Object System.Uri('http://' + $ip + ':' + $port + '/ISAPI/System/deviceInfo')
    $cc = New-Object System.Net.CredentialCache
    $cc.Add($uri, 'Digest', $cred); $cc.Add($uri, 'Basic', $cred)
    $req = [System.Net.HttpWebRequest]::Create($uri)
    $req.Credentials = $cc; $req.Timeout = 3000; $req.ReadWriteTimeout = 3000
    $resp = $req.GetResponse()
    try {
      $txt = (New-Object System.IO.StreamReader($resp.GetResponseStream())).ReadToEnd()
      return ($txt -match 'DeviceInfo' -or $txt -match 'deviceName')
    } finally { $resp.Close() }
  } catch { return $false }
}
function Get-LocalSubnets {
  $list = @()
  foreach ($ni in [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
    if ($ni.OperationalStatus -ne 'Up' -or $ni.NetworkInterfaceType -eq 'Loopback') { continue }
    foreach ($ua in $ni.GetIPProperties().UnicastAddresses) {
      if ($ua.Address.AddressFamily -ne 'InterNetwork') { continue }
      $o = $ua.Address.ToString().Split('.')
      if ($o[0] -eq '169') { continue }
      $list += ($o[0] + '.' + $o[1] + '.' + $o[2])
    }
  }
  return @($list | Select-Object -Unique)
}
function Find-Dvr([string]$dir, [int]$port, $cred, [string]$hint) {
  $cache = Join-Path $dir 'dvr_ip.txt'
  $tried = @{}
  $first = @()
  if (Test-Path $cache) { $first += (Get-Content $cache -Raw).Trim() }
  if ($hint) { $first += $hint }
  foreach ($ip in $first) {
    if (-not $ip -or $tried[$ip]) { continue }
    $tried[$ip] = $true
    if (Test-Dvr $ip $port $cred) { Set-Content $cache $ip -Encoding ASCII; return $ip }
  }
  foreach ($sn in (Get-LocalSubnets)) {
    $jobs = @{}
    1..254 | ForEach-Object {
      $ip = $sn + '.' + $_
      if ($tried[$ip]) { return }
      $c = New-Object System.Net.Sockets.TcpClient
      $jobs[$ip] = @{ c = $c; t = $c.ConnectAsync($ip, $port) }
    }
    Start-Sleep -Milliseconds 900
    $open = @()
    foreach ($k in $jobs.Keys) {
      $j = $jobs[$k]
      if ($j.t.Status -eq 'RanToCompletion' -and $j.c.Connected) { $open += $k }
      try { $j.c.Close() } catch {}
    }
    foreach ($ip in $open) {
      $tried[$ip] = $true
      if (Test-Dvr $ip $port $cred) { Set-Content $cache $ip -Encoding ASCII; return $ip }
    }
  }
  return $null
}
