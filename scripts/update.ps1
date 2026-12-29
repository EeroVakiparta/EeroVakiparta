# Redraw the profile stats images with this computer's gh login, then commit and push.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

git pull --ff-only
$env:GH_TOKEN = gh auth token
$env:PYTHONIOENCODING = "utf-8"
python -X utf8 scripts/build_stats.py
if ($LASTEXITCODE -ne 0) { throw "build_stats.py failed" }
Remove-Item Env:GH_TOKEN

git add assets
git diff --cached --quiet
if ($LASTEXITCODE -eq 0) {
    "No change."
} else {
    git commit -m "Update stats images"
    git push
}
