[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$PartsDirectory,
    [Parameter(Mandatory=$true)][string]$ArchiveName
)
$ErrorActionPreference = 'Stop'
$dir = (Resolve-Path -LiteralPath $PartsDirectory).Path
$manifestPath = Join-Path $dir ($ArchiveName + '.parts.json')
if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) { throw "Missing parts manifest: $manifestPath" }
$m = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
if ($m.archive_name -ne $ArchiveName) { throw 'Archive name does not match parts manifest.' }
$partial = Join-Path $dir ($ArchiveName + '.assembling')
$final = Join-Path $dir $ArchiveName
if (Test-Path -LiteralPath $partial) { throw "Temporary output already exists: $partial" }
if (Test-Path -LiteralPath $final) { throw "Refusing to overwrite existing archive: $final" }
$complete = $false
try {
    $out = [System.IO.File]::Open($partial, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
    try {
        foreach ($part in $m.parts) {
            $p = Join-Path $dir $part.name
            if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { throw "Missing archive part: $p" }
            $item = Get-Item -LiteralPath $p
            if ($item.Length -ne [long]$part.size_bytes) { throw "Wrong size: $($part.name)" }
            $partHash = (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLower()
            if ($partHash -ne $part.sha256) { throw "Wrong SHA-256: $($part.name)" }
            $input = [System.IO.File]::OpenRead($p)
            try { $input.CopyTo($out) }
            finally { $input.Dispose() }
        }
        $out.Flush($true)
    }
    finally { $out.Dispose() }
    if ((Get-Item -LiteralPath $partial).Length -ne [long]$m.archive_size_bytes) { throw 'Combined archive size mismatch.' }
    $actual = (Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $m.archive_sha256) { throw "Combined archive SHA-256 mismatch: $actual" }
    Move-Item -LiteralPath $partial -Destination $final
    $complete = $true
    Write-Output "Verified and assembled: $final"
    Write-Output "SHA-256: $actual"
}
finally {
    if (-not $complete -and (Test-Path -LiteralPath $partial)) { Remove-Item -LiteralPath $partial }
}
