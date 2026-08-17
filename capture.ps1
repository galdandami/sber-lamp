param([string]$url)
$url | Set-Content -Path (Join-Path $PSScriptRoot "redirect_captured.txt") -Encoding UTF8
