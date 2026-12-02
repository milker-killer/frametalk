$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$dist = Join-Path $root 'dist'

New-Item -ItemType Directory -Force -Path $dist | Out-Null
foreach ($file in @('index.html', 'styles.css', 'app.js', 'config.js', 'api.js')) {
  Copy-Item (Join-Path $root $file) (Join-Path $dist $file) -Force
}

Write-Host '[ok] dist synced: index.html, styles.css, app.js, config.js, api.js'