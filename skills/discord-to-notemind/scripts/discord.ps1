<#
Reads the channel that is open in the Discord desktop app through Windows UI Automation.

  discord.ps1 -Step messages -Work <folder>   newest to oldest, one JSON file per message in raw\
  discord.ps1 -Step links    -Work <folder>   one link per image in links.json (borrows the clipboard)
  discord.ps1 -Step images   -Work <folder>   downloads to orig\, upright and resized JPEGs in img\

Each step stops after -Seconds and prints "RUN AGAIN" when work is left; run it again to continue.
Output holds counts and message ids only, never message text or links.
#>
param(
  [Parameter(Mandatory)][ValidateSet('messages','links','images')][string]$Step,
  [Parameter(Mandatory)][string]$Work,
  [int]$Seconds = 100,
  [int]$Limit = 0,
  [int]$LongestSide = 1400,
  [int]$Quality = 85
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $Work | Out-Null
$Work = (Resolve-Path $Work).Path
$raw = Join-Path $Work 'raw'; $linkFile = Join-Path $Work 'links.json'; $channelFile = Join-Path $Work 'channel.txt'
$clock = [Diagnostics.Stopwatch]::StartNew()
function TimeLeft { $clock.Elapsed.TotalSeconds -lt $Seconds }
function ReadLinks {
  $found = @{}
  if (Test-Path $linkFile) { (Get-Content $linkFile -Raw -Encoding utf8 | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $found[$_.Name] = $_.Value } }
  $found
}

if ($Step -eq 'images') {
  Add-Type -AssemblyName System.Drawing
  [Net.ServicePointManager]::SecurityProtocol = 'Tls12'
  $orig = Join-Path $Work 'orig'; $img = Join-Path $Work 'img'; New-Item -ItemType Directory -Force $orig, $img | Out-Null
  $links = ReadLinks; $client = New-Object Net.WebClient; $ready = 0; $failed = @(); $stopped = $false
  $codec = [Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object MimeType -eq 'image/jpeg'
  $options = New-Object Drawing.Imaging.EncoderParameters 1
  $options.Param[0] = New-Object Drawing.Imaging.EncoderParameter([Drawing.Imaging.Encoder]::Quality, [long]$Quality)
  $turns = @{2='RotateNoneFlipX';3='Rotate180FlipNone';4='Rotate180FlipX';5='Rotate90FlipX';6='Rotate90FlipNone';7='Rotate270FlipX';8='Rotate270FlipNone'}
  foreach ($key in $links.Keys) {
    $target = Join-Path $img "$key.jpg"
    if (Test-Path $target) { $ready++; continue }
    if (-not (TimeLeft)) { $stopped = $true; break }
    $uri = [Uri]$links[$key]
    if ($uri.Scheme -ne 'https' -or $uri.Host -notin 'cdn.discordapp.com', 'media.discordapp.net') { $failed += "$key (unexpected host)"; continue }
    $file = Join-Path $orig ($key + [IO.Path]::GetExtension($uri.AbsolutePath))
    try {
      if (-not (Test-Path $file)) { $client.DownloadFile($uri, "$file.part"); Move-Item "$file.part" $file }
      $source = [Drawing.Image]::FromFile($file)
    } catch { $failed += "$key$([IO.Path]::GetExtension($uri.AbsolutePath)) (download or format)"; continue }
    if ($source.PropertyIdList -contains 274) { $turn = $turns[[int]$source.GetPropertyItem(274).Value[0]]; if ($turn) { $source.RotateFlip($turn) } }
    # [double] matters: Min(1, 0.4) picks the integer overload and returns 0.
    $scale = [Math]::Min([double]1, [double]$LongestSide / [Math]::Max($source.Width, $source.Height))
    $width = [int][Math]::Max(1, [Math]::Round($source.Width * $scale)); $height = [int][Math]::Max(1, [Math]::Round($source.Height * $scale))
    $canvas = New-Object Drawing.Bitmap $width, $height; $draw = [Drawing.Graphics]::FromImage($canvas)
    $draw.Clear([Drawing.Color]::White); $draw.InterpolationMode = 'HighQualityBicubic'; $draw.PixelOffsetMode = 'HighQuality'
    $draw.DrawImage($source, (New-Object Drawing.Rectangle 0, 0, $width, $height)); $canvas.Save($target, $codec, $options)
    $draw.Dispose(); $canvas.Dispose(); $source.Dispose(); $ready++
  }
  "images ready: $ready of $($links.Count)"
  if ($failed) { "NOT CONVERTED: $($failed -join ', ')" }
  if ($stopped) { 'RUN AGAIN' }
  return
}

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
$Element = [Windows.Automation.AutomationElement]; $Type = [Windows.Automation.ControlType]
$window = Get-Process Discord -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0 | Select-Object -First 1
if (-not $window) { throw 'Discord has no open window.' }
$root = $Element::FromHandle($window.MainWindowHandle)
function Is($property, $value) { New-Object Windows.Automation.PropertyCondition($property, $value) }
function ById($id) { $root.FindFirst('Descendants', (Is $Element::AutomationIdProperty $id)) }
function Button($name) { New-Object Windows.Automation.AndCondition((Is $Element::ControlTypeProperty $Type::Button), (Is $Element::NameProperty $name)) }
function Press($item) { $item.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() }
function Show($id) { $item = ById $id; if ($item) { $item.GetCurrentPattern([Windows.Automation.ScrollItemPattern]::Pattern).ScrollIntoView() } }
function WaitFor([scriptblock]$test, $milliseconds = 5000) {
  $wait = [Diagnostics.Stopwatch]::StartNew()
  while ($wait.ElapsedMilliseconds -lt $milliseconds) { try { $value = & $test } catch { $value = $null }; if ($value) { return $value }; Start-Sleep -Milliseconds 60 }
}
$cache = New-Object Windows.Automation.CacheRequest
$Element::NameProperty, $Element::AutomationIdProperty, $Element::ControlTypeProperty, $Element::ClassNameProperty, [Windows.Automation.ValuePattern]::ValueProperty | ForEach-Object { $cache.Add($_) }
$cache.TreeScope = [Windows.Automation.TreeScope]'Element,Descendants'; $cache.TreeFilter = [Windows.Automation.Automation]::RawViewCondition
# Every message loaded right now, oldest first: @{id; item}. The channel's own start block uses the channel id as message id.
function Loaded {
  $stack = New-Object Collections.Stack; $stack.Push($root.GetUpdatedCache($cache)); $found = @()
  while ($stack.Count) {
    $item = $stack.Pop()
    if ($item.Cached.AutomationId -match '^chat-messages-(\d+)-(\d+)$') { $found += [pscustomobject]@{ channel = $Matches[1]; id = [decimal]$Matches[2]; item = $item }; continue }
    foreach ($child in $item.CachedChildren) { $stack.Push($child) }
  }
  @($found | Sort-Object id)
}
function Tree($item) {
  $node = [ordered]@{ t = $item.Cached.ControlType.ProgrammaticName.Replace('ControlType.', '') }
  if ($item.Cached.Name) { $node.n = $item.Cached.Name }; if ($item.Cached.AutomationId) { $node.i = $item.Cached.AutomationId }; if ($item.Cached.ClassName) { $node.c = $item.Cached.ClassName }
  $value = $item.GetCachedPropertyValue([Windows.Automation.ValuePattern]::ValueProperty); if ($value) { $node.v = $value }
  $children = @(foreach ($child in $item.CachedChildren) { Tree $child }); if ($children.Count) { $node.k = $children }
  $node
}

$loaded = Loaded
if (-not $loaded.Count) { throw 'No messages are visible. Open the channel first.' }
$channel = $loaded[0].channel
if (Test-Path $channelFile) { if ((Get-Content $channelFile -Raw).Trim() -ne $channel) { throw 'Discord shows a different channel than this work folder holds.' } }
else { $channel | Out-File $channelFile -Encoding ascii }

if ($Step -eq 'messages') {
  New-Item -ItemType Directory -Force $raw | Out-Null
  $seen = @{}; Get-ChildItem $raw -Filter *.json | ForEach-Object { $seen[$_.BaseName] = 1 }
  function Keep { $new = 0; foreach ($entry in $script:loaded) { $id = "$($entry.id)"; if (-not $seen[$id]) { Tree $entry.item | ConvertTo-Json -Depth 60 -Compress | Out-File (Join-Path $raw "$id.json") -Encoding utf8; $seen[$id] = 1; $new++ } }; $new }
  $bottom = Join-Path $Work 'newest.txt'
  if (-not (Test-Path $bottom)) {
    # Down to the newest message first, so nothing posted after the visible part is missed.
    $still = 0
    while ($still -lt 2 -and (TimeLeft)) { $last = $loaded[-1].id; [void](Keep); Show "chat-messages-$channel-$last"; Start-Sleep -Milliseconds 1100; $loaded = Loaded; if ($loaded[-1].id -eq $last) { $still++ } else { $still = 0 } }
    if ($still -lt 2) { 'RUN AGAIN'; return }
    "$($loaded[-1].id)" | Out-File $bottom -Encoding ascii
  }
  $still = 0; $done = $false
  while (TimeLeft) {
    $new = Keep; $first = $loaded[0].id
    "loaded=$($loaded.Count) new=$new total=$($seen.Count)"
    if ("$first" -eq $channel) { $done = $true; break }
    Show "chat-messages-$channel-$first"; Start-Sleep -Milliseconds 1100; $loaded = Loaded
    if ($loaded[0].id -eq $first) { $still++; if ($still -ge 5) { break } } else { $still = 0 }
  }
  if ($done) { 'REACHED THE START OF THE CHANNEL' } elseif ($still -ge 5) { 'STOPPED: no older messages load, and the start of the channel was not seen. Check the window.' } else { 'RUN AGAIN' }
  return
}

# links: open each image, More > Copy Media Link, read the clipboard, close.
$links = ReadLinks; $problems = @(); $added = 0; $stopped = $false
function Reach($id) {
  for ($try = 0; $try -lt 200 -and (TimeLeft); $try++) {
    if (ById "chat-messages-$channel-$id") { return $true }
    $now = Loaded; if (-not $now.Count) { return $false }
    if ([decimal]$id -lt $now[0].id) { Show "chat-messages-$channel-$($now[0].id)" } elseif ([decimal]$id -gt $now[-1].id) { Show "chat-messages-$channel-$($now[-1].id)" } else { return $false }
    Start-Sleep -Milliseconds 900
  }
  $false
}
$isImage = { param($message) @($message.FindAll('Descendants', (Is $Element::ControlTypeProperty $Type::Button)) | Where-Object { $_.Current.ClassName -like 'clickableWrapper_*' }) }
$kept = @{}
try { $before = [Windows.Forms.Clipboard]::GetDataObject(); if ($before) { foreach ($format in $before.GetFormats($false)) { try { $kept[$format] = $before.GetData($format) } catch {} } } } catch {}
try {
  :all foreach ($file in (Get-ChildItem $raw -Filter *.json | Sort-Object { [decimal]$_.BaseName })) {
    $id = $file.BaseName; $count = [regex]::Matches([IO.File]::ReadAllText($file.FullName), '"c":"clickableWrapper_').Count
    for ($index = 0; $index -lt $count; $index++) {
      $key = "$id-$index"; if ($links[$key]) { continue }
      if ($Limit -and $added -ge $Limit) { break all }
      if (-not (TimeLeft)) { $stopped = $true; break all }
      $got = $false
      for ($try = 0; $try -lt 3 -and -not $got; $try++) {
        if (-not (Reach $id)) { break }
        $buttons = & $isImage (ById "chat-messages-$channel-$id"); if ($buttons.Count -ne $count) { Start-Sleep -Milliseconds 400; continue }
        Press $buttons[$index]
        $viewer = WaitFor { $root.FindFirst('Descendants', (Is $Element::NameProperty 'Media Viewer Modal')) }; if (-not $viewer) { continue }
        $more = WaitFor { $viewer.FindFirst('Descendants', (Button 'More')) }
        if ($more) {
          [Windows.Forms.Clipboard]::SetText("pending-$key"); Press $more
          $copy = WaitFor { ById 'image-menu-media-viewer-copy-link' } 3000
          if ($copy) {
            Press $copy; $text = WaitFor { $now = [Windows.Forms.Clipboard]::GetText(); if ($now -and $now -ne "pending-$key") { $now } } 3000
            if ($text -match "^https://[^/]+/attachments/$channel/\d+/") { $links[$key] = $text; $got = $true; $added++ }
          }
        }
        $close = $viewer.FindFirst('Descendants', (Button 'Close')); if ($close) { try { Press $close } catch {} }
        [void](WaitFor { -not $root.FindFirst('Descendants', (Is $Element::NameProperty 'Media Viewer Modal')) } 3000)
      }
      if ($got) { $links | ConvertTo-Json | Out-File $linkFile -Encoding utf8 } elseif (TimeLeft) { $problems += $key } else { $stopped = $true; break all }
    }
  }
} finally {
  try {
    if ($kept.Count) { $data = New-Object Windows.Forms.DataObject; foreach ($format in $kept.Keys) { if ($null -ne $kept[$format]) { $data.SetData($format, $kept[$format]) } }; [Windows.Forms.Clipboard]::SetDataObject($data, $true) }
    else { [Windows.Forms.Clipboard]::Clear() }
    'clipboard restored'
  } catch { 'CLIPBOARD NOT RESTORED' }
}
"links: $($links.Count) (added $added)"
if ($problems) { "NO LINK: $($problems -join ', ')" }
if ($stopped) { 'RUN AGAIN' }
