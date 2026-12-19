# Downloads the official CPU (no-CUDA) Windows builds of COLMAP and OpenMVS from GitHub
# into %LOCALAPPDATA%\photos-to-3d and writes tools.json next to this script.
# Run only after the user has agreed to the download (~130 MB + ~25 MB).
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'photos-to-3d'
New-Item -ItemType Directory -Force $root | Out-Null
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Get-Release($repo, $pattern) {
    $rel = Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest" -Headers @{ 'User-Agent' = 'photos-to-3d' }
    $asset = $rel.assets | Where-Object { $_.name -match $pattern } | Select-Object -First 1
    if (-not $asset) { throw "No asset matching '$pattern' in $repo $($rel.tag_name)" }
    return $asset
}

function Install-Zip($repo, $pattern, $dirName) {
    $dest = Join-Path $root $dirName
    if (Test-Path $dest) { Write-Host "$dirName already installed"; return $dest }
    $a = Get-Release $repo $pattern
    $zip = Join-Path $root $a.name
    Write-Host ("Downloading {0} ({1:N0} MB) from {2}" -f $a.name, ($a.size / 1MB), $a.browser_download_url)
    Invoke-WebRequest $a.browser_download_url -OutFile $zip -UseBasicParsing
    Expand-Archive $zip -DestinationPath $dest -Force
    Remove-Item $zip
    return $dest
}

$colmapDir = Install-Zip 'colmap/colmap' '^colmap-x64-windows-nocuda\.zip$' 'colmap'
$mvsDir    = Install-Zip 'cdcseacave/openMVS' '^OpenMVS_Windows_x64\.zip$' 'openmvs'

$colmap = Get-ChildItem $colmapDir -Recurse -Include 'COLMAP.bat', 'colmap.exe' | Sort-Object { $_.Name -ne 'COLMAP.bat' } | Select-Object -First 1
$densify = Get-ChildItem $mvsDir -Recurse -Filter 'DensifyPointCloud.exe' | Select-Object -First 1
if (-not $colmap) { throw 'colmap executable not found after unpacking' }
if (-not $densify) { throw 'OpenMVS executables not found after unpacking' }

$blender = Get-ChildItem 'C:\Program Files\Blender Foundation' -Recurse -Filter 'blender.exe' -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending | Select-Object -First 1

$tools = [ordered]@{
    colmap  = $colmap.FullName
    openmvs = $densify.DirectoryName
    blender = if ($blender) { $blender.FullName } else { '' }
}
$out = Join-Path $PSScriptRoot 'tools.json'
$tools | ConvertTo-Json | Set-Content -Encoding utf8 $out
Write-Host "Wrote $out"
$tools | Format-List
